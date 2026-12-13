# Changelog

## 0.1.0 — 2026-12-13

首个公开版本 / First public release.

- 把 Universal Score Studio 的 `score.json` 换算成简谱：1–7、休止 0、八度点、减时线、附点、增时线
- 多声部：SATB 分行、钢琴按谱号拆左右手、其他乐器按 part 分行；声部可勾选并重新排版
- 出版物式排版：共用时间网格、每行谱表与小节号、按拍组连接减时线、临时记号同小节只写一次、整小节休止居中
- 歌词逐字对齐，超宽自动缩字；A4 比例 SVG 页（1160×1642）
- 面板：作品栏、声部选择、每行拍数 8/12/16/24、字号 14–36、翻页、Esc 关闭
- 导出整份 SVG 与打印用 HTML（`@page A4`）
- 四个 Agent 工具：`jianpu_studio_status` / `works` / `convert` / `export`
