#!/usr/bin/env python3
"""List the files the Store offers for a package family (through store.rg-adguard.net) and read package manifests
#
# SPDX-License-Identifier: BSD-2-Clause-Patent
without downloading the packages (HTTP range requests on the zip)."""
import sys, re, io, zipfile, urllib.request, urllib.parse, html, json

UA = 'Mozilla/5.0'

def links(pfn, ring='Retail', kind='PackageFamilyName'):
    data = urllib.parse.urlencode({'type': kind, 'url': pfn, 'ring': ring, 'lang': 'en-US'}).encode()
    req = urllib.request.Request('https://store.rg-adguard.net/api/GetFiles', data=data,
                                 headers={'User-Agent': UA, 'Content-Type': 'application/x-www-form-urlencoded'})
    page = urllib.request.urlopen(req, timeout=60).read().decode('utf-8', 'replace')
    out = []
    for m in re.finditer(r'<a href="([^"]+)"[^>]*>([^<]+)</a>.*?</td>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>', page, re.S):
        out.append({'url': html.unescape(m.group(1)), 'name': m.group(2), 'sha1': m.group(4).strip(), 'size': m.group(5).strip()})
    return out

class Ranged(io.RawIOBase):
    """a seekable read-only view of [base, base+size) of an HTTP resource"""
    def __init__(self, url, base=0, size=None):
        self.url, self.base, self.pos = url, base, 0
        if size is None:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Range': 'bytes=0-0'})
            with urllib.request.urlopen(req, timeout=60) as r:
                size = int(r.headers['Content-Range'].split('/')[1])
        self.size = size
        self.fetched = 0
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos
    def read(self, n=-1):
        if n < 0 or self.pos + n > self.size:
            n = self.size - self.pos
        if n <= 0:
            return b''
        a = self.base + self.pos
        req = urllib.request.Request(self.url, headers={'User-Agent': UA, 'Range': 'bytes=%d-%d' % (a, a + n - 1)})
        with urllib.request.urlopen(req, timeout=120) as r:
            d = r.read()
        self.pos += len(d); self.fetched += len(d)
        return d
    def readinto(self, b):
        d = self.read(len(b)); b[:len(d)] = d; return len(d)

def manifest(url):
    """-> list of (inner name, manifest xml text); a bundle gives its own manifest and every inner package's"""
    f = Ranged(url)
    z = zipfile.ZipFile(io.BufferedReader(f, 1 << 16))
    names = z.namelist()
    res = []
    if 'AppxManifest.xml' in names:
        res.append(('', z.read('AppxManifest.xml').decode('utf-8-sig', 'replace')))
    if 'AppxMetadata/AppxBundleManifest.xml' in names:
        res.append(('bundle', z.read('AppxMetadata/AppxBundleManifest.xml').decode('utf-8-sig', 'replace')))
    return res, f, z

def brief(xml):
    ident = re.search(r'<Identity\b[^>]*>', xml)
    fams = re.findall(r'<TargetDeviceFamily\b[^>]*>', xml)
    deps = re.findall(r'<PackageDependency\b[^>]*>', xml)
    g = lambda s, k: (re.search(k + r'="([^"]*)"', s) or [None, ''])[1]
    return {'identity': {k: g(ident.group(0), k) for k in ('Name', 'Version', 'ProcessorArchitecture')} if ident else None,
            'families': [(g(s, 'Name'), g(s, 'MinVersion'), g(s, 'MaxVersionTested')) for s in fams],
            'deps': [(g(s, 'Name'), g(s, 'MinVersion')) for s in deps]}

if __name__ == '__main__':
    if sys.argv[1] == 'list':
        for e in links(sys.argv[2], *(sys.argv[3:4])):
            print(e['name'], e['size'])
    elif sys.argv[1] == 'man':
        want = sys.argv[3]
        for e in links(sys.argv[2]):
            if e['name'] == want:
                res, f, z = manifest(e['url'])
                for n, x in res:
                    print(n, json.dumps(brief(x)))
                print('fetched', f.fetched, 'of', f.size)
    elif sys.argv[1] == 'url':
        # manifests straight from delivery links (one per line on stdin: name<TAB>url)
        for line in sys.stdin:
            name, url = line.rstrip('\n').split('\t')
            try:
                res, f, z = manifest(url)
                for n, x in res:
                    print(name, n, json.dumps(brief(x)))
                print(name, 'fetched', f.fetched, 'of', f.size)
            except Exception as ex:
                print(name, 'ERROR', ex)
