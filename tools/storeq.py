#!/usr/bin/env python3
#
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Read appx/appxbundle/msix manifests straight from delivery links without downloading the packages
(HTTP range requests on the zip; inner packages of a bundle are stored uncompressed, so they are read
through a sub-range view of the bundle).

usage: storeq.py url [--jobs N] < list      list: one 'name<TAB>url' per line (extra TAB fields ignored)
       storeq.py file PATH...               same output for local files

Output: one JSON object per input line:
  {"name", "size", "identity", "families", "deps", "bundle": bool,
   "inner": [ {file, arch, identity, families, deps} for every application package in a bundle ],
   "qual": {arch: bool}    per application package (or the package itself): TargetDeviceFamily
                           Windows.Mobile/Windows.Universal with MinVersion <= 10.0.15254.x}
The links come from the Store (e.g. store.rg-adguard.net used by hand in a browser); this script does not
query that site.
"""
import sys, re, io, zipfile, urllib.request, json, concurrent.futures

UA = 'Mozilla/5.0'
OS = (10, 0, 15254)


class Ranged(io.RawIOBase):
    """a seekable read-only view of [base, base+size) of an HTTP resource or a local file"""
    def __init__(self, url, base=0, size=None):
        self.url, self.base, self.pos, self.fetched = url, base, 0, 0
        self.local = None if url.startswith('http') else open(url, 'rb')
        if size is None:
            if self.local:
                self.local.seek(0, 2); size = self.local.tell()
            else:
                req = urllib.request.Request(url, headers={'User-Agent': UA, 'Range': 'bytes=0-0'})
                with urllib.request.urlopen(req, timeout=60) as r:
                    size = int(r.headers['Content-Range'].split('/')[1])
        self.size = size

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0 or self.pos + n > self.size:
            n = self.size - self.pos
        if n <= 0:
            return b''
        a = self.base + self.pos
        if self.local:
            self.local.seek(a); d = self.local.read(n)
        else:
            for attempt in range(3):
                try:
                    req = urllib.request.Request(self.url, headers={'User-Agent': UA, 'Range': 'bytes=%d-%d' % (a, a + n - 1)})
                    with urllib.request.urlopen(req, timeout=120) as r:
                        d = r.read()
                    break
                except Exception:
                    if attempt == 2:
                        raise
        self.pos += len(d); self.fetched += len(d)
        return d

    def readinto(self, b):
        d = self.read(len(b)); b[:len(d)] = d; return len(d)

    def sub(self, off, size):
        return Ranged(self.url, self.base + off, size) if not self.local else _LocalSub(self.local, self.base + off, size)


class _LocalSub(Ranged):
    def __init__(self, fh, base, size):
        self.url, self.base, self.pos, self.fetched, self.local, self.size = '', base, 0, 0, fh, size


def attr(s, k):
    m = re.search(r'\b' + k + r'="([^"]*)"', s)
    return m.group(1) if m else ''


def brief(xml):
    ident = re.search(r'<(?:\w+:)?Identity\b[^>]*>', xml)
    fams = re.findall(r'<(?:\w+:)?TargetDeviceFamily\b[^>]*>', xml)
    deps = re.findall(r'<(?:\w+:)?PackageDependency\b[^>]*>', xml)
    return {'identity': {k: attr(ident.group(0), k) for k in ('Name', 'Version', 'ProcessorArchitecture')} if ident else None,
            'families': [(attr(s, 'Name'), attr(s, 'MinVersion'), attr(s, 'MaxVersionTested')) for s in fams],
            'deps': [(attr(s, 'Name'), attr(s, 'MinVersion')) for s in deps]}


def vt(v):
    return tuple(int(x) for x in v.split('.'))


def qualifies(families):
    return any(n in ('Windows.Mobile', 'Windows.Universal') and vt(mn)[:3] <= OS for n, mn, _ in families)


def read_manifest(z):
    names = z.namelist()
    if 'AppxManifest.xml' in names:
        return decode(z.read('AppxManifest.xml'))
    return None


def decode(b):
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16', 'replace')
    return b.decode('utf-8-sig', 'replace')


def inspect(name, url):
    f = Ranged(url)
    z = zipfile.ZipFile(io.BufferedReader(f, 1 << 16))
    out = {'name': name, 'size': f.size, 'bundle': False, 'inner': [], 'qual': {}}
    names = z.namelist()
    m = read_manifest(z)
    if m:
        b = brief(m)
        out.update(b)
        out['qual'][b['identity']['ProcessorArchitecture'] or 'neutral'] = qualifies(b['families'])
    if 'AppxMetadata/AppxBundleManifest.xml' in names:
        bx = decode(z.read('AppxMetadata/AppxBundleManifest.xml'))
        out['bundle'] = True
        bi = re.search(r'<(?:\w+:)?Identity\b[^>]*>', bx)
        out['identity'] = {'Name': attr(bi.group(0), 'Name'), 'Version': attr(bi.group(0), 'Version')}
        infos = {i.filename: i for i in z.infolist()}
        for p in re.findall(r'<(?:\w+:)?Package\b[^>]*>', bx):
            if attr(p, 'Type') != 'application':
                continue
            fn, arch = attr(p, 'FileName'), attr(p, 'Architecture') or 'neutral'
            e = {'file': fn, 'arch': arch}
            if arch in ('arm', 'arm64', 'neutral'):
                info = infos.get(fn) or infos.get(fn.replace('\\', '/'))
                if info is None or info.compress_type != 0:
                    e['error'] = 'inner package missing or compressed'
                else:
                    # local header: 30 bytes + name + extra; read it to find the data start
                    f.seek(info.header_offset)
                    h = f.read(30)
                    start = info.header_offset + 30 + int.from_bytes(h[26:28], 'little') + int.from_bytes(h[28:30], 'little')
                    sub = f.sub(start, info.file_size)
                    iz = zipfile.ZipFile(io.BufferedReader(sub, 1 << 16))
                    im = read_manifest(iz)
                    if im:
                        e.update(brief(im))
                        if fn.replace('\\', '/').startswith('AppxMetadata/'):
                            e['stub'] = True     # bundle stub package (AppxMetadata\Stub\...), not the app
                        else:
                            out['qual'][arch] = qualifies(e['families'])
                    else:
                        e['error'] = 'no AppxManifest.xml'
                    f.fetched += sub.fetched
            out['inner'].append(e)
    out['fetched'] = f.fetched
    return out


def run(items, jobs):
    def one(it):
        try:
            return inspect(*it)
        except Exception as ex:
            return {'name': it[0], 'error': repr(ex)}
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        for r in ex.map(one, items):
            print(json.dumps(r), flush=True)


if __name__ == '__main__':
    jobs = 6
    if '--jobs' in sys.argv:
        i = sys.argv.index('--jobs'); jobs = int(sys.argv[i + 1]); del sys.argv[i:i + 2]
    if sys.argv[1] == 'url':
        items = []
        for line in sys.stdin:
            if line.strip():
                p = line.rstrip('\n').split('\t')
                items.append((p[0], p[1]))
        run(items, jobs)
    elif sys.argv[1] == 'file':
        run([(p.rsplit('/', 1)[-1], p) for p in sys.argv[2:]], jobs)
