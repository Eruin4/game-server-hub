#!/usr/bin/env python3
"""Check Compose, YAML, shell and Python source with local, configurable rules."""

import argparse
import ast
import fnmatch
import io
import json
from pathlib import Path
import re
import sys
import tokenize


DEFAULT_CONFIG = Path(__file__).with_name('antislop_rules.json')


def matches(patterns, text, substitutions=None):
    for pattern in patterns:
        for key, value in (substitutions or {}).items():
            pattern = pattern.replace('{' + key + '}', re.escape(value))
        if '{key}' not in pattern and '{name}' not in pattern:
            if re.search(pattern, text, re.IGNORECASE):
                return True
    return False


def split_comment(line):
    quote = None
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif char == '\\' and quote != "'":
            escaped = True
        elif char == quote:
            quote = None
        elif quote is None and char in "\"'":
            quote = char
        elif quote is None and char == '#' and (index == 0 or line[index - 1].isspace()):
            return line[:index], line[index + 1:].strip()
    return line, ''


def source_parts(source, suffix):
    lines = source.splitlines()
    parts = [split_comment(line) for line in lines]
    if suffix == '.py':
        parts = [(line, '') for line in lines]
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT:
                row, column = token.start
                parts[row - 1] = (lines[row - 1][:column], token.string[1:].strip())
    return parts


def excluded(path, root, config):
    relative = path.relative_to(root).as_posix()
    return any(fnmatch.fnmatch(relative, pattern) for pattern in config['exclude'])


def scan_file(path, root, config):
    source = path.read_text(encoding='utf-8')
    lines = source.splitlines()
    if re.search(config['generated_header'], '\n'.join(lines[:5])):
        return []
    parts = source_parts(source, path.suffix)
    tree = ast.parse(source, filename=path.name) if path.suffix == '.py' else None
    literal_assignments = {}
    if tree is not None:
        for node in ast.walk(tree):
            pairs = []
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                pairs = [(target.id, node.value.value, target.lineno)
                         for target in targets if isinstance(target, ast.Name)]
            elif isinstance(node, ast.Dict):
                pairs = [(key.value, value.value, key.lineno) for key, value in zip(node.keys, node.values)
                         if isinstance(key, ast.Constant) and isinstance(value, ast.Constant)]
            elif isinstance(node, ast.keyword) and isinstance(node.value, ast.Constant):
                pairs = [(node.arg, node.value.value, node.lineno)]
            for key, value, line in pairs:
                if isinstance(key, str) and isinstance(value, str):
                    literal_assignments.setdefault(line, []).append((key, value))
    ignored = set()
    for index, (_, comment) in enumerate(parts):
        if re.search(config['ignore_marker'], comment):
            ignored.add(index + 1)
            if not parts[index][0].strip():
                ignored.add(index + 2)
    license_lines = set()
    block = []
    for index, (code, comment) in enumerate(parts + [('', '')]):
        if comment and not code.strip():
            block.append(index)
        else:
            if any(re.search(config['license_comment'], parts[n][1]) for n in block):
                license_lines.update(n + 1 for n in block)
            block = []
    rules = {rule['id']: rule for rule in config['rules']}
    findings = {}

    def emit(rule_id, line, kind=None):
        if line in ignored or not rules[rule_id].get('enabled', True):
            return
        rule = rules[rule_id]
        finding = dict(file=path.relative_to(root).as_posix(), line=line,
                       rule=rule_id, severity=rule['severity'], message=rule['message'])
        if kind:
            finding['kind'] = kind
            finding['message'] = 'KIND=' + kind
        findings[(line, rule_id)] = finding

    for index, (code, comment) in enumerate(parts):
        line = index + 1
        next_code = next((item[0].strip() for item in parts[index + 1:] if item[0].strip()), '')
        key_match = re.match(r'[-\s]*([\w.-]+)\s*[:=]', code.strip() or next_code)
        substitutions = {'key': key_match[1].replace('_', ' ')} if key_match else {}
        for rule in rules.values():
            if rule['scope'] == 'comment':
                if line in license_lines or re.search(config['why_comment'], comment):
                    continue
                target = comment
            elif rule['scope'] == 'all':
                target = code + ' ' + comment
            elif rule['scope'] in ('code', 'structural'):
                target = code
            else:
                continue
            if target and matches(rule['patterns'], target, substitutions):
                emit(rule['id'], line)
        secret_rule = rules['hardcoded-secret']
        for kind, pattern in secret_rule['signatures'].items():
            if re.search(pattern, code):
                emit('hardcoded-secret', line, kind)
        assignments = list(literal_assignments.get(line, []))
        if tree is None:
            for pattern in secret_rule['assignments']:
                assignments.extend((match['key'], match['value'].strip().rstrip(',').strip().strip('"\''))
                                   for match in re.finditer(pattern, code))
        for key, value in assignments:
            if re.search(secret_rule['nonsecret_keys'], key):
                continue
            if matches(secret_rule['safe_values'], value):
                continue
            for kind, key_pattern in secret_rule['kinds'].items():
                if re.search(key_pattern, key):
                    emit('hardcoded-secret', line, kind)
                    break
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = node.body
                doc = ast.get_docstring(node)
                if doc:
                    name = node.name.replace('_', ' ')
                    if matches(rules['comment-signature']['patterns'], doc.strip(), {'name': name}):
                        emit('comment-signature', body[0].lineno)
                    body = body[1:]
                if body and all(isinstance(item, ast.Pass) or
                                isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant) and
                                item.value.value is Ellipsis for item in body):
                    emit('stub-body', node.lineno)
                if len(body) == 1 and isinstance(body[0], ast.Return):
                    value = body[0].value
                    stub_rule = rules['stub-body']
                    constant = value is None or (isinstance(value, ast.Constant) and
                                                 value.value in stub_rule['constant_returns'])
                    empty = (stub_rule['empty_container_returns'] and
                             isinstance(value, (ast.List, ast.Tuple, ast.Dict, ast.Set)) and
                             not (value.keys if isinstance(value, ast.Dict) else value.elts))
                    if constant or empty:
                        emit('stub-body', node.lineno)
            if isinstance(node, ast.ExceptHandler):
                if all(isinstance(item, ast.Pass) or isinstance(item, ast.Expr) and
                       isinstance(item.value, ast.Constant) and item.value.value is Ellipsis
                       for item in node.body):
                    emit('empty-handler', node.lineno)
                elif all(isinstance(item, (ast.Return, ast.Assign, ast.AnnAssign)) for item in node.body):
                    emit('silent-fallback', node.lineno)
            for field in ('body', 'orelse', 'finalbody'):
                block = getattr(node, field, None)
                if not isinstance(block, list):
                    continue
                terminated = False
                for statement in block:
                    if terminated:
                        emit('dead-code', statement.lineno)
                    if isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                        terminated = True
    return sorted(findings.values(), key=lambda finding: (finding['line'], finding['rule']))


def scan(path, config):
    if path.is_symlink():
        raise ValueError('symbolic link target is not scanned')
    root = path if path.is_dir() else path.parent
    candidates = sorted(path.rglob('*')) if path.is_dir() else [path]
    findings = []
    for candidate in candidates:
        if candidate.is_symlink() or any(parent.is_symlink() for parent in candidate.parents):
            continue
        if excluded(candidate, root, config) or not candidate.is_file():
            continue
        if any(fnmatch.fnmatch(candidate.name, pattern) for pattern in config['include']):
            findings.extend(scan_file(candidate, root, config))
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--json', action='store_true', help='emit a JSON array')
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding='utf-8'))
        if not args.path.exists():
            raise ValueError('scan target does not exist')
        findings = scan(args.path.absolute(), config)
    except (OSError, ValueError, SyntaxError, tokenize.TokenError, KeyError, TypeError, re.error):
        print('antislop: cannot scan target or load configuration', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for finding in findings:
            print('{file}:{line}:{rule}:{message}'.format(**finding))
    return int(any(finding['severity'] == 'error' for finding in findings))


if __name__ == '__main__':
    sys.exit(main())
