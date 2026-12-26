"""Dò vết và khoanh vùng ảnh hưởng, chỉ đọc. Dùng trước khi sửa lỗi hoặc thêm tính năng.

  P=runtime/env/py/Scripts/python.exe -B -X utf8
  $P M03/do_vet.py cau "Câu cần dò" [--online] [--tavily]   câu đi qua từng công đoạn, chốt nào chặn
  $P M03/do_vet.py ham khop_tin.not_yet                     ai dùng hàm hay hằng này, ca kiểm nào giữ nó
  $P M03/do_vet.py doi [mốc Git] [--chay]                   vùng ảnh hưởng của phần đang sửa, chạy luôn ca liên quan

Quan hệ giữa các hàm đọc từ mã bằng ast mỗi lần chạy nên không bị cũ như một bảng chép tay.
"""
import ast
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend/app"
NEAR = 2  # số bước gọi còn coi là ảnh hưởng trực tiếp


def units(tree):
    """Hàm, lớp và hằng ở mức ngoài cùng, kèm dòng đầu và cuối."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name, node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                for name in target.elts if isinstance(target, ast.Tuple) else [target]:
                    if isinstance(name, ast.Name):
                        yield name.id, node


def names_used(tree, node, module, known):
    """Các đơn vị mà node nhắc tới, theo tên đã import trong cùng tệp."""
    alias, direct = {}, {}
    for item in ast.walk(tree):
        if isinstance(item, ast.ImportFrom):
            source = (item.module or "").split(".")[-1]
            for name in item.names:
                shown = name.asname or name.name
                if name.name in known:
                    alias[shown] = name.name
                elif source in known and name.name in known[source]:
                    direct[shown] = f"{source}.{name.name}"
        elif isinstance(item, ast.Import):
            for name in item.names:
                last = name.name.split(".")[-1]
                if last in known:
                    alias[name.asname or last] = last
    found = set()
    for item in ast.walk(node):
        if isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name) and item.value.id in alias:
            target = alias[item.value.id]
            if item.attr in known[target]:
                found.add(f"{target}.{item.attr}")
        elif isinstance(item, ast.Name):
            if item.id in direct:
                found.add(direct[item.id])
            elif item.id in known.get(module, {}):
                found.add(f"{module}.{item.id}")
    return found


def graph():
    """(đơn vị, vị trí), ai dùng ai, và ca kiểm nào nhắc tới đơn vị nào."""
    trees = {p.stem: (p, ast.parse(p.read_text("utf8"))) for p in [*APP.glob("*.py"), ROOT / "M03/demo.py"]}
    known = {module: {name: node for name, node in units(tree)} for module, (_, tree) in trees.items()}
    where, users, tests = {}, defaultdict(set), defaultdict(set)
    for module, (path, tree) in trees.items():
        for name, node in known[module].items():
            me = f"{module}.{name}"
            where[me] = (path, node.lineno, node.end_lineno, (ast.get_docstring(node) or "").split("\n")[0] if hasattr(node, "body") else "")
            for used in names_used(tree, node, module, known) - {me}:
                users[used].add(me)
    for path in (ROOT / "tests").glob("test_*.py"):
        tree = ast.parse(path.read_text("utf8"))
        for name, node in units(tree):
            for used in names_used(tree, node, "", known):
                tests[used].add((path.name, name))
    return where, users, tests


def spread(start, users):
    """Khoảng cách gọi ngược từ phần sửa tới mọi nơi dùng nó."""
    far, line = {s: 0 for s in start}, list(start)
    while line:
        here = line.pop(0)
        for user in users[here]:
            if user not in far:
                far[user] = far[here] + 1
                line.append(user)
    return far


def show(start, data):
    where, users, tests = data
    far = spread(start, users)
    for name in start:
        path, line, _, doc = where[name]
        print(f"{path.relative_to(ROOT).as_posix()}:{line}  {name}  {doc}")
    print("\nNơi chịu ảnh hưởng, gần trước:")
    for name, step in sorted(far.items(), key=lambda x: (x[1], x[0])):
        if step:
            path, line, _, doc = where[name]
            print(f"  {step}. {path.relative_to(ROOT).as_posix()}:{line}  {name}  {doc[:90]}")
    near = {t for name, step in far.items() if step <= NEAR for t in tests[name]}
    every = {t[0] for name in far for t in tests[name]}
    bare = [n for n in start if not any(tests[u] for u, step in spread([n], users).items() if step <= NEAR)]
    print(f"\nCa kiểm giữ phần này: {len(near)} ca trong {len({f for f, _ in near})} tệp")
    for file in sorted({f for f, _ in near}):
        print(f"  tests/{file}: " + ", ".join(sorted(n for f, n in near if f == file)[:6]))
    if bare:
        print("CHƯA có ca kiểm nào ở gần, nên viết trước khi sửa: " + ", ".join(bare))
    print("Tệp kiểm chạy trước khi commit: " + " ".join("tests/" + f for f in sorted(every)))
    return sorted({"tests/" + f for f, _ in near})


def changed(ref):
    """Đơn vị có dòng đang khác so với mốc Git."""
    text = subprocess.run(["git", "diff", "-U0", ref, "--", "backend/app", "M03/demo.py"], cwd=ROOT, capture_output=True, encoding="utf8", check=True).stdout
    found, path = set(), None
    where = graph()[0]
    for line in text.splitlines():
        if line.startswith("+++ "):
            path = ROOT / line[6:]
        elif m := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line):
            first, last = int(m[1]), int(m[1]) + max(int(m[2] or 1), 1) - 1
            found |= {name for name, (p, a, b, _) in where.items() if p == path and a <= last and first <= b}
    return sorted(found)


def trace(claim, online, tavily):
    """Chạy một lượt kiểm thật và ghi lại kết quả ở ranh giới từng công đoạn."""
    sys.path.insert(0, str(ROOT))
    from backend.app import bao_truc_tuyen, khop_tin, ket_luan_tin, kiem_tin, tach_y, tim_tavily, van_ban, so_lieu_mo
    from backend.app.hop_dong import Snapshot
    if not tavily:
        tim_tavily._key = lambda: None
    calls, depth = [], [0]

    def watch(name, function):
        def inner(*args, **kwargs):
            depth[0] += 1
            try:
                out = function(*args, **kwargs)
            finally:
                depth[0] -= 1
            if not depth[0]:
                calls.append((name, out))
            return out
        return inner

    guards = {n: f for n, f in vars(khop_tin).items() if callable(f) and getattr(f, "__module__", "") == khop_tin.__name__ and not n.startswith("_")}
    original = kiem_tin.examine

    def examine(text, item, first, second, others=()):
        calls.clear()
        for name, function in guards.items():
            setattr(khop_tin, name, watch(name, function))
        try:
            label, code, why = original(text, item, first, second, others)
        finally:
            for name, function in guards.items():
                setattr(khop_tin, name, function)
        points = lambda s: "-" if not s else "/".join(f"{x:.2f}" for x in s)
        print(f"  [{label}] {item['host']} {item.get('date') or 'không rõ ngày'}, liên quan {item['similarity']:.2f}, PhoBERT {points(first)}, "
              f"đọc chính {points(second)} (ủng hộ/bác bỏ/thiếu)")
        print(f"      câu đọc: {text}\n      đoạn: {item['passage'][:260]!r}\n      chốt: {code or '-'} {why}")
        if label == "NEI":
            said = [f"{n}={v if not isinstance(v, list) else [str(x[0]) for x in v]}" for n, v in calls if v not in (False, [], None, 0, 0.)]
            low = [] if not second else [f"đọc chính cao nhất {max(second[:2]):.2f} < {ket_luan_tin.STRONG}"] if max(second[:2]) < ket_luan_tin.STRONG else []
            if item["similarity"] < ket_luan_tin.SAME_EVENT:
                low.append(f"liên quan {item['similarity']:.2f} (ủng hộ cần {ket_luan_tin.SUPPORT_EVENT}, bác bỏ cần {ket_luan_tin.SAME_EVENT})")
            print("      vì sao không kết luận: " + "; ".join([*low, *said] or ["không có tín hiệu"]) + (f"; chốt xét cuối: {calls[-1][0]}" if calls else ""))
        return label, code, why

    kiem_tin.examine = examine
    print("1. Tách mệnh đề (van_ban.extract)")
    for c in van_ban.extract(kiem_tin._document(claim, False, False), Snapshot()).claims:
        text = c.normalized_claim
        print(f"  {'chọn' if c.selected else 'bỏ  '} {c.checkability_status}: {text}")
        prop, why = so_lieu_mo.parse(text)
        print("     2. Số liệu (so_lieu_mo.parse): " + (f"{prop.code} {prop.year} {prop.phrase}" if prop else f"không, {why}"))
        parts = tach_y.ideas(text)
        print(f"     3. Tách ý (tach_y.ideas): {len(parts)} ý" + "".join(f"\n        - {p}" for p in parts if len(parts) > 1))
    print("4. Tìm bài, đọc, chốt (kiem_tin._judge_news, ket_luan_tin.examine)")
    report = kiem_tin.check(claim, online)
    print("5. Kết quả (weigh, _judge_ideas)")
    for row in report["claims"]:
        print(f"  {row['label']}: {row['text']}\n     {row['reason']}")
        for part in row.get("parts", []):
            print(f"     - {part['label']}: {part['text']}")
    for note in report["warnings"]:
        print("  Cảnh báo: " + note)


def main(args):
    flags = {a for a in args if a.startswith("--")}
    plain = [a for a in args if not a.startswith("--")]
    if len(plain) == 2 and plain[0] == "cau":
        return trace(plain[1], "--online" in flags or "--tavily" in flags, "--tavily" in flags)
    if len(plain) == 2 and plain[0] == "ham":
        data = graph()
        found = [n for n in data[0] if n == plain[1] or n.split(".")[1] == plain[1]]
        if not found:
            raise SystemExit("Không có hàm hoặc hằng này. Gõ dạng tệp.tên, ví dụ khop_tin.not_yet.")
        return show(found, data)
    if plain and plain[0] == "doi":
        found = changed(plain[1] if len(plain) > 1 else "HEAD")
        if not found:
            print("Không có hàm nào đổi trong backend/app và M03/demo.py.")
            return None
        files = show(found, graph())
        if "--chay" in flags and files:
            raise SystemExit(subprocess.run([sys.executable, "-B", "-X", "utf8", "M03/kiem_tra.py", *files], cwd=ROOT).returncode)
        return None
    print(__doc__)
    return None


if __name__ == "__main__":
    main(sys.argv[1:])
