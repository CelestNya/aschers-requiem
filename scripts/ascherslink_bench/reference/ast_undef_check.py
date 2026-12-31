# -*- coding: utf-8 -*-
"""Conservative module-level undefined-name checker (catches missing imports in functions)."""
import ast
import builtins
import sys

BUILTINS = set(dir(builtins)) | {'__file__', '__name__', '__doc__', '__package__'}


def collect_globals(tree):
    g = set(BUILTINS)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            g.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in ast.walk(node):
                if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store):
                    g.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            g.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                g.add(a.asname or (a.name.split('.')[0] if isinstance(node, ast.Import) else a.name))
        elif isinstance(node, (ast.For, ast.With)):
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    g.add(n.id)
        elif isinstance(node, ast.Try):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                    g.add(sub.id)
                if isinstance(sub, ast.ExceptHandler) and sub.name:
                    g.add(sub.name)
    return g


def check_file(path):
    tree = ast.parse(open(path, encoding='utf-8').read(), path)
    g = collect_globals(tree)
    errs = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            local_bound = set(a.arg for a in node.args.args + node.args.kwonlyargs)
            if node.args.vararg:
                local_bound.add(node.args.vararg.arg)
            if node.args.kwarg:
                local_bound.add(node.args.kwarg.arg)
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    local_bound.add(n.id)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    local_bound.add(n.name)
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    for a in n.names:
                        local_bound.add(a.asname or a.name.split('.')[0])
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not node:
                    local_bound.add(n.name)
            # comprehension targets are local to comprehensions; exclude them conservatively
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    if n.id not in local_bound and n.id not in g:
                        errs.append((node.name, n.lineno, n.id))
    return errs


if __name__ == '__main__':
    bad = 0
    for p in sys.argv[1:]:
        errs = check_file(p)
        if errs:
            bad = 1
            print(p)
            for e in errs[:40]:
                print('  UNDEF in %s line %s: %s' % e)
    if not bad:
        print('AST_UNDEF_OK')
    sys.exit(bad)
