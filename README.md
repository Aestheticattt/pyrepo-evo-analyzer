# pyrepo-evo-analyzer

2026 年《开源软件基础》课程考核项目：**基于 Git 底层挖掘与 AST/LibCST/Z3 的开源 Python 仓库演化规律分析工具**。

## 核心特性与课程开源技术栈

- **Git 底层挖掘（`subprocess.run` + `git log --all --oneline --no-abbrev-commit` + `git cat-file -p / --batch`）**：直接解析原始 Commit 对象，统计提交生命周期、意图分类、Top-10 贡献集中度与 50% Bus Factor。
- **双语法树静态分析（`ast` + `libcst`）**：跨历史发布标签度量 McCabe 圈复杂度、文档率、类型注解率、注释密度、`f-string` 与代码坏味道，并提供 `BareExceptSafeTransformer` 保格式自动重构。
- **形式化质量门禁验证（`z3-solver`）**：使用 `z3.Solver` 判定版本是否通过质量门禁，并用 `z3.Optimize` 求解最小工程工作量重构方案。
- **动态追踪、契约与测试保障**：集成 `pysnooper` 动态变量追踪、`icontract` 前后置契约、`graphviz` DOT 图导出以及 `pytest + coverage`（实测覆盖率 **96%**）。

## 快速运行

```bash
pip install -r requirements.txt
git clone https://github.com/psf/requests.git repos/requests
PYTHONPATH=src python -m pyrepo_evo.cli --repo repos/requests --out outputs --figures docs/figures
```

### 分析本项目或其他 Python 仓库

安装依赖后，在项目根目录用 PowerShell 运行以下命令，结果会写入独立目录。

```powershell
$env:PYTHONPATH = "src"
python -m pyrepo_evo.cli --repo . --source-root src/pyrepo_evo --out outputs/self --figures docs/figures/self
```

`--source-root` 相对于目标仓库根目录，递归选择该目录中的所有已提交 Python 文件。传入 `.` 会包含测试和示例。省略该参数时沿用 Requests 的源码筛选规则。

没有标签时，工具分析当前 HEAD 的一次快照，不包含未提交的修改。有标签时仍按原规则选取版本。若 HEAD 没有提交，或任一选中版本的源码目录下没有 Python 文件，工具会报错并停止分析。

## 运行自动化测试与覆盖率

```bash
PYTHONPATH=src coverage run --source=pyrepo_evo -m pytest -v
coverage report -m
```

## 分析产物

运行完成后将在本地生成：
- `outputs/analysis_results.json`：全量提交统计、跨版本 AST/LibCST 度量与 Z3 门禁求解结果
- `outputs/pysnooper_trace.log`：PySnooper 动态执行追踪日志
- `docs/figures/`：演化统计高清图表（PNG）与 Graphviz 依赖/拓扑图（DOT）
