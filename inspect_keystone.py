#!/usr/bin/env python3
"""READ-ONLY Keystone repo inspector (no network, writes nothing but its own report file).

Run from the Keystone repo root:    py inspect_keystone.py
It prints a Markdown report and saves it to your system TEMP folder (never inside the repo).
Safety: it NEVER opens .env / .env.* files (it lists only variable NAMES found in *.example files),
never prints file contents except package.json scripts/dependency NAMES+versions, and redacts nothing
because it reads no secrets. Review the report before pasting it back.
"""
import json, os, re, subprocess, sys, tempfile

SKIP = {'node_modules', '.next', '.git', '.vercel', 'dist', 'build', 'coverage', '.turbo', '__pycache__', '.venv', 'venv'}
SECRET_FILE = re.compile(r'^\.env(\..*)?$')
out = []


def p(*a): out.append(' '.join(str(x) for x in a))


def git(*args):
    try:
        return subprocess.run(['git', *args], capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e:
        return f'(git unavailable: {e})'


def walk(root, maxdepth=6):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        if d.count(os.sep) - root.count(os.sep) > maxdepth: dirs[:] = []
        for f in files: yield os.path.join(d, f)


p('# Keystone inspection report\n')
p('## 1. Git (read-only)')
p('- branch:', git('branch', '--show-current') or '(detached)')
p('- HEAD:', git('log', '-1', '--oneline'))
p('- uncommitted changes:', len(git('status', '--porcelain').splitlines()), 'file(s)')
st = git('status', '--porcelain').splitlines()
for l in st[:25]: p('   ', l)
p('- local branches:', ', '.join(b.strip().lstrip('* ') for b in git('branch').splitlines())[:600])
p('- remotes (names only):', ', '.join(sorted({l.split()[0] for l in git('remote', '-v').splitlines()})) or '(none)')
p('- ahead/behind main:', git('rev-list', '--left-right', '--count', 'main...HEAD') or 'n/a')

p('\n## 2. package.json')
if os.path.exists('package.json'):
    pk = json.load(open('package.json', encoding='utf8'))
    p('- name:', pk.get('name'), '| node engines:', pk.get('engines'))
    p('- scripts:', json.dumps(pk.get('scripts', {})))
    deps = {**pk.get('dependencies', {}), **pk.get('devDependencies', {})}
    keys = ['next', 'react', 'react-dom', 'typescript', 'eslint', 'eslint-config-next', 'tailwindcss', '@supabase/supabase-js', '@supabase/ssr',
            '@supabase/auth-helpers-nextjs', 'next-auth', '@clerk/nextjs', 'vitest', 'jest', '@playwright/test', 'playwright', 'zod', 'shadcn-ui', 'lucide-react']
    p('- key packages:', ', '.join(f'{k}@{deps[k]}' for k in keys if k in deps) or '(none matched)')
    p('- package manager lockfile:', ', '.join(f for f in ('package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'bun.lockb') if os.path.exists(f)) or 'none')
else:
    p('- package.json NOT FOUND in this folder (run from the repo root)')

p('\n## 3. Config files present (names only)')
for f in ('next.config.js', 'next.config.mjs', 'next.config.ts', 'middleware.ts', 'src/middleware.ts', 'middleware.js', 'tsconfig.json', 'vercel.json',
          '.eslintrc.json', 'eslint.config.mjs', 'eslint.config.js', 'tailwind.config.ts', 'tailwind.config.js', 'components.json', '.env.example', '.env.local.example'):
    if os.path.exists(f): p('-', f)
p('- env files present (NOT opened):', ', '.join(sorted(f for f in os.listdir('.') if SECRET_FILE.match(f))) or 'none')
names = set()
for f in ('.env.example', '.env.local.example'):
    if os.path.exists(f):
        for l in open(f, encoding='utf8', errors='replace'):
            m = re.match(r'\s*([A-Z0-9_]+)\s*=', l)
            if m: names.add(m.group(1))
p('- env variable NAMES in example files:', ', '.join(sorted(names)) or '(no example file)')
for f in ('next.config.js', 'next.config.mjs', 'next.config.ts'):
    if os.path.exists(f):
        txt = open(f, encoding='utf8', errors='replace').read()
        flags = [k for k in ('serverActions', 'bodySizeLimit', 'middlewareClientMaxBodySize', 'experimental', 'rewrites', 'headers', 'output', 'serverExternalPackages') if k in txt]
        p(f'- {f} mentions:', ', '.join(flags) or 'nothing notable')
for f in ('middleware.ts', 'src/middleware.ts', 'middleware.js'):
    if os.path.exists(f):
        txt = open(f, encoding='utf8', errors='replace').read()
        m = re.search(r'matcher\s*:\s*(\[[^\]]*\]|[^\n,}]+)', txt)
        p(f'- {f} matcher:', (m.group(1).strip()[:300] if m else '(no matcher found)'), '| uses supabase:', 'supabase' in txt.lower(), '| uses next-auth/clerk:', bool(re.search(r'next-auth|clerk', txt, re.I)))

p('\n## 4. Router and routes (paths only)')
root = 'src' if os.path.isdir('src/app') or os.path.isdir('src/pages') else '.'
app = os.path.join(root, 'app'); pages = os.path.join(root, 'pages')
p('- router:', 'App Router' if os.path.isdir(app) else '', 'Pages Router' if os.path.isdir(pages) else '')
for base in (app, pages):
    if os.path.isdir(base):
        files = sorted(os.path.relpath(f, '.') for f in walk(base) if re.search(r'(page|route|layout|loading|error)\.(t|j)sx?$|\.(t|j)sx?$', f))
        p(f'- {base}: {len(files)} source files; first 120:')
        for f in files[:120]: p('   ', f.replace('\\', '/'))

p('\n## 5. Existing tools (Rent Roll / I&E) and navigation - files that mention them')
pat = re.compile(r'rent[\s_-]?roll|i&e|\bI\s*&\s*E\b|income[\s_-]*(and|&)[\s_-]*expense', re.I)
hits = []
for f in walk('.'):
    if f.endswith(('.ts', '.tsx', '.js', '.jsx', '.mjs')) and os.path.getsize(f) < 400_000:
        try:
            if pat.search(open(f, encoding='utf8', errors='replace').read()): hits.append(os.path.relpath(f, '.').replace('\\', '/'))
        except OSError: pass
for h in sorted(hits)[:80]: p('-', h)
p('- (total files mentioning them:', len(hits), ')')

p('\n## 6. Auth / data-access signals (counts of files, no contents)')
sig = {'supabase client': r'createClient|createServerClient|createBrowserClient', 'getUser/getSession': r'getUser\(|getSession\(|auth\(\)|useSession',
       'role/permission checks': r'\brole\b|isAdmin|permission', 'fetch to external backend': r'process\.env\.[A-Z_]*(URL|API|BACKEND)[A-Z_]*', 'FormData/file upload': r'formData\(|FormData|multipart',
       'child_process / python': r'child_process|spawn\(|python', 'feature flags': r'NEXT_PUBLIC_[A-Z_]*(FLAG|ENABLE)|FEATURE_'}
cnt = {k: 0 for k in sig}
for f in walk('.'):
    if f.endswith(('.ts', '.tsx', '.js', '.jsx', '.mjs')) and os.path.getsize(f) < 400_000:
        try: t = open(f, encoding='utf8', errors='replace').read()
        except OSError: continue
        for k, rx in sig.items():
            if re.search(rx, t): cnt[k] += 1
for k, v in cnt.items(): p(f'- {k}: {v} file(s)')

p('\n## 7. Existing tests / CI (paths only)')
for f in sorted(f for f in walk('.') if re.search(r'(\.test\.|\.spec\.)(t|j)sx?$', f))[:20]: p('-', os.path.relpath(f, '.').replace('\\', '/'))
for f in walk('.github') if os.path.isdir('.github') else []: p('-', f.replace('\\', '/'))

p('\n## 8. What I still need pasted (small files only; REMOVE any keys/tokens first)')
p('1. The navigation/sidebar component that lists Rent Roll and I&E')
p('2. One existing tool page (e.g. the Rent Roll page) and its API route, if any')
p('3. The auth helper used to protect a route (the function you call to get the current user)')
p('4. next.config.* and middleware.* (with secrets removed)')
txt = '\n'.join(out)
dest = os.path.join(tempfile.gettempdir(), 'keystone-inspection.md')
open(dest, 'w', encoding='utf8').write(txt)
print(txt)
print(f'\n[report also saved to {dest}; nothing inside the repo was written or modified]')
