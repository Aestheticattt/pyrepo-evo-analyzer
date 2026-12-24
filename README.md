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

## 运行自动化测试与覆盖率

```bash
PYTHONPATH=src coverage run --source=pyrepo_evo -m pytest -v
coverage report -m
```

## 完整课程报告

详见 [docs/开源软件基础课程大作业报告.md](docs/开源软件基础课程大作业报告.md)。
