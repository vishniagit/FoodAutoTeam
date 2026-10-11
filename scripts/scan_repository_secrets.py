"""Heuristic current-tree scan; reports locations, never matched secret literals."""
import json
import os
from pathlib import Path
import re
import sys

IGNORED={'.pnpm-store','.aws','.git','.tools','.venv','node_modules','.next','artifacts','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.codex','.agents'}
RULES={
 'private_key':re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
 'provider_key':re.compile(r'\bsk-[A-Za-z0-9_-]{24,}\b'),
 'aws_access_key':re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
 'literal_credential':re.compile(r'(?i)\b(?:api_key|access_token|refresh_token|client_secret|password)\b\s*[:=]\s*[\"\x27]([^\"\x27\r\n]{16,1000})[\"\x27]'),
}
SAFE_VALUE_PREFIXES=('${','os.getenv(','env:','postgresql+','<','example:','fixture:')

def scan(root:Path):
 root=root.resolve();findings=[]
 for parent,dirs,files in os.walk(root,followlinks=False):
  dirs[:]=[name for name in dirs if name not in IGNORED]
  for name in files:
   path=Path(parent)/name
   if path.is_symlink() or not path.resolve().is_relative_to(root) or path.stat().st_size>2_000_000:continue
   try:content=path.read_text(encoding='utf-8')
   except (UnicodeDecodeError,OSError):continue
   for category,pattern in RULES.items():
    for match in pattern.finditer(content):
     value=match.group(1) if category=='literal_credential' else match.group()
     if category=='literal_credential' and (value.startswith(SAFE_VALUE_PREFIXES) or not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value)):continue
     findings.append({'path':path.relative_to(root).as_posix(),'line':content.count('\n',0,match.start())+1,'category':category})
 return findings

def main():
 root=Path(__file__).resolve().parents[1]
 findings=scan(root)
 print(json.dumps({'findings':findings,'count':len(findings),'scope':'current_text_tree_heuristic_no_history_no_values'},ensure_ascii=False,indent=2))
 return 1 if findings else 0

if __name__=='__main__':sys.exit(main())
