#!/usr/bin/env python3
"""
py-context - Extract module and its dependencies for LLM context
"""
import ast
import subprocess
import sys
import tomllib
from pathlib import Path
from collections import defaultdict


def get_imports(filepath):
    """Extract imported modules from a Python file using AST."""
    try:
        with open(filepath) as f:
            tree = ast.parse(f.read(), filepath)
    except:
        return []
    
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)
    
    return imports


def annotation_to_str(node):
    """Convert an AST annotation node to string."""
    if node is None:
        return None
    return ast.unparse(node)


def format_arg(arg):
    """Format a function argument with optional type hint."""
    if arg.annotation:
        return f"{arg.arg}: {annotation_to_str(arg.annotation)}"
    return arg.arg


def get_function_signature(node):
    """Extract full function signature from AST node."""
    args = []
    
    # Regular args
    for arg in node.args.args:
        args.append(format_arg(arg))
    
    # *args
    if node.args.vararg:
        args.append(f"*{format_arg(node.args.vararg)}")
    
    # **kwargs
    if node.args.kwarg:
        args.append(f"**{format_arg(node.args.kwarg)}")
    
    args_str = ', '.join(args)
    
    # Return type
    if node.returns:
        return f"({args_str}) -> {annotation_to_str(node.returns)}"
    return f"({args_str})"


def get_definitions(filepath):
    """Extract function/class/method definitions from a Python file."""
    try:
        with open(filepath) as f:
            tree = ast.parse(f.read(), filepath)
    except:
        return []
    
    defs = []
    
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefix = 'async def' if isinstance(node, ast.AsyncFunctionDef) else 'def'
            sig = get_function_signature(node)
            defs.append((prefix, node.name, sig, node.lineno, None))
        
        elif isinstance(node, ast.ClassDef):
            defs.append(('class', node.name, '', node.lineno, None))
            
            # Get methods
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    prefix = 'async def' if isinstance(item, ast.AsyncFunctionDef) else 'def'
                    sig = get_function_signature(item)
                    defs.append((prefix, item.name, sig, item.lineno, node.name))
    
    return defs


def find_project_root(start_path):
    """Find project root by looking for common markers."""
    current = Path(start_path).resolve()
    markers = ['pyproject.toml', 'setup.py', '.git', 'requirements.txt']
    
    while current != current.parent:
        for marker in markers:
            if (current / marker).exists():
                return current
        current = current.parent
    
    return Path.cwd()


def build_module_graph(root_dir):
    """Build graph of all Python modules in directory."""
    root = Path(root_dir)
    modules = {}
    imports = defaultdict(list)
    
    for pyfile in root.rglob("*.py"):
        rel_path = pyfile.relative_to(root)
        module_name = str(rel_path.with_suffix('')).replace('/', '.').replace('\\', '.')
        modules[module_name] = pyfile
        imports[module_name] = get_imports(pyfile)
    
    return modules, imports


def find_upstream_downstream(target_module, modules, imports):
    """Find upstream (dependencies) and downstream (dependents) of target."""
    upstream = set()
    for imp in imports[target_module]:
        for mod in modules:
            if mod == imp or mod.endswith('.' + imp) or imp.startswith(mod):
                upstream.add(mod)
    
    downstream = set()
    target_short = target_module.split('.')[-1]
    for mod, mod_imports in imports.items():
        if mod == target_module:
            continue
        for imp in mod_imports:
            if imp == target_module or imp == target_short or imp.endswith('.' + target_short):
                downstream.add(mod)
    
    return upstream, downstream


def get_non_py_files(root_dir):
    """Get all non-.py git-tracked files."""
    try:
        result = subprocess.run(
            ["git", "ls-files"],
            capture_output=True,
            text=True,
            check=True,
            cwd=root_dir
        )
        files = [f for f in result.stdout.strip().split("\n") if f]
        non_py = [f for f in files if not f.endswith('.py')]
        return non_py
    except subprocess.CalledProcessError:
        return []


def output_file_human_tar(filepath, root_dir):
    """Output a file in human-tar format (filename:content per line)."""
    if isinstance(filepath, str):
        filepath = root_dir / filepath
        rel_path = filepath.relative_to(root_dir)
    else:
        rel_path = filepath.relative_to(root_dir)
    
    try:
        content = filepath.read_text()
        if not content.strip():
            print(f"HUMAN-TAR:empty:{rel_path}")
        else:
            for line in content.splitlines():
                print(f"{rel_path}:{line}")
    except Exception as e:
        print(f"# Error reading {rel_path}: {e}", file=sys.stderr)


def get_entry_points(root_dir):
    """Parse pyproject.toml for entry points."""
    pyproject = root_dir / 'pyproject.toml'
    if not pyproject.exists():
        return {}
    
    try:
        with open(pyproject, 'rb') as f:
            data = tomllib.load(f)
        return data.get('project', {}).get('scripts', {})
    except:
        return {}


def get_script_help(script_name):
    """Run script with --help and capture output."""
    try:
        result = subprocess.run(
            [script_name, '--help'],
            capture_output=True,
            text=True,
            timeout=5
        )
        return result.stdout or result.stderr
    except:
        return None


def cmd_module(target_arg):
    """Handle 'py-context module <target>' command."""
    target_path = Path(target_arg)
    if target_path.exists() and target_path.is_file():
        root_dir = find_project_root(target_path.parent)
        target_file = target_path
    else:
        root_dir = find_project_root(Path.cwd())
        file_path = root_dir / (target_arg.replace('.', '/') + '.py')
        if not file_path.exists():
            print(f"Error: Could not find {target_arg} as file or module")
            print(f"  Looked for: {file_path}")
            sys.exit(1)
        target_file = file_path
    
    modules, imports = build_module_graph(root_dir)
    
    rel_path = target_file.relative_to(root_dir)
    target_module = str(rel_path.with_suffix('')).replace('/', '.').replace('\\', '.')
    
    if target_module not in modules:
        print(f"Error: {target_module} not found in module graph")
        print(f"Available modules: {', '.join(sorted(modules.keys())[:10])}...")
        sys.exit(1)
    
    upstream, downstream = find_upstream_downstream(target_module, modules, imports)
    non_py_files = get_non_py_files(root_dir)
    
    # Manifest
    all_files = [rel_path] + [modules[m].relative_to(root_dir) for m in sorted(upstream)] + non_py_files
    print("HUMAN-TAR:manifest")
    for f in all_files:
        print(f"HUMAN-TAR:manifest:{f}")
    print("HUMAN-TAR:end-manifest")
    
    # Header to stderr
    print(f"# TARGET: {target_module} ({rel_path})", file=sys.stderr)
    print(f"# UPSTREAM (dependencies): {len(upstream)} modules", file=sys.stderr)
    for mod in sorted(upstream):
        print(f"#   - {mod}", file=sys.stderr)
    print(f"# DOWNSTREAM (dependents): {len(downstream)} modules", file=sys.stderr)
    for mod in sorted(downstream):
        print(f"#   - {mod}", file=sys.stderr)
    print(f"# NON-PY FILES: {len(non_py_files)}", file=sys.stderr)
    
    output_file_human_tar(modules[target_module], root_dir)
    for mod in sorted(upstream):
        output_file_human_tar(modules[mod], root_dir)
    for f in sorted(non_py_files):
        output_file_human_tar(f, root_dir)


def cmd_summary():
    """Handle 'py-context summary' command."""
    root_dir = find_project_root(Path.cwd())
    modules, _ = build_module_graph(root_dir)
    entry_points = get_entry_points(root_dir)
    
    # Function definitions
    print("# DEFINITIONS")
    for mod_name in sorted(modules.keys()):
        filepath = modules[mod_name]
        defs = get_definitions(filepath)
        if defs:
            print(f"## {mod_name}")
            for kind, name, sig, lineno, parent_class in defs:
                if parent_class:
                    print(f"    {kind} {name}{sig}  # L{lineno}")
                else:
                    print(f"  {kind} {name}{sig}  # L{lineno}")
    
    # Entry points
    if entry_points:
        print("\n# ENTRY POINTS")
        for name, target in entry_points.items():
            print(f"  {name} = {target}")
        
        # --help output
        print("\n# SCRIPT HELP")
        for name in entry_points:
            help_text = get_script_help(name)
            if help_text:
                print(f"## {name} --help")
                for line in help_text.splitlines():
                    print(f"  {line}")
            else:
                print(f"## {name} --help")
                print(f"  (not installed or no --help)")


def cmd_scripts():
    """Handle 'py-context scripts' command - list entry points and their --help."""
    root_dir = find_project_root(Path.cwd())
    entry_points = get_entry_points(root_dir)
    
    if not entry_points:
        print("No entry points found in pyproject.toml")
        return
    
    print("# ENTRY POINTS")
    for name, target in entry_points.items():
        print(f"  {name} = {target}")
    
    print("\n# SCRIPT HELP")
    for name in entry_points:
        print(f"## {name} --help")
        help_text = get_script_help(name)
        if help_text:
            for line in help_text.splitlines():
                print(f"  {line}")
        else:
            print(f"  (not installed or no --help)")
        print()


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  py-context module <file.py|module.name>")
        print("  py-context summary")
        print("  py-context scripts")
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    if cmd == 'summary':
        cmd_summary()
    elif cmd == 'scripts':
        cmd_scripts()
    elif cmd == 'module':
        if len(sys.argv) < 3:
            print("Usage: py-context module <file.py|module.name>")
            sys.exit(1)
        cmd_module(sys.argv[2])
    else:
        # Backwards compat: treat bare arg as module
        cmd_module(cmd)


if __name__ == "__main__":
    main()