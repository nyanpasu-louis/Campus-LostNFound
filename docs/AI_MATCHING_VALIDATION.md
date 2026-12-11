# 本地 AI 与多模态匹配验证

本验证脚本使用主仓库中的 Chinese-CLIP 管线和 `MatchingService`，以少量模拟拾得记录检查三种失主输入是否能完成特征提取、候选排序和解释输出：

1. 失主只上传图片；
2. 失主上传图片和物品描述；
3. 失主只填写物品描述。

模拟拾得记录均包含图片和描述。脚本会分别计算实际存在的图→图、图→文、文→图和文→文相似度，并融合类别、时间、地点评分。它使用内存候选仓储，不需要数据库。

## 运行

在主仓库根目录执行，替换成你自己的 Python 环境和模型权重路径：

```powershell
..\ai_validation_prototype\.venv\Scripts\python.exe scripts\validate_multimodal_matching.py `
  --weights ..\项目\clip_cn_rn50.pt `
  --device cpu
```

也可以通过 `--output-dir <目录>` 指定报告输出目录。默认输出到系统临时目录 `campus-lost-found-multimodal-validation`。模型权重文件不随仓库提交。

## 本次记录

- [可读报告](../tests/fixtures/matching/multimodal_validation_report.md)
- [完整 JSON 分项结果](../tests/fixtures/matching/multimodal_validation_results.json)
- [演示图片来源与许可](../tests/fixtures/matching/SOURCES.md)

本次使用 RN50、CPU、1024 维本地特征；三种输入模式的正确候选均排第 1。权重 SHA-256 和每个候选的分项分数见报告及 JSON。

## 验证边界

这组验证有 4 条模拟拾得记录，已知正确候选只有 1 条；正例图片和描述来自公开图片样例，一个错时错地的干扰项复用同一张保温瓶图片。它证明这三种模态路径在当前代码和权重下可以跑通，并展示排序过程；样本量不足以证明真实场景的准确率或线上可靠性。数据库读写、投稿表单 UI 和完整用户流程仍需其他模块接入。
