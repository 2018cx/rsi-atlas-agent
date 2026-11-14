# 下游提示词来源

本版只有六份提示词，位于 src/rsi_atlas/core/prompts/：common、audit、pilot、pilot_assess、pilot_review、evidence_score。

这些文本根据后九步题包的接口与审查条件重新编写，不是恢复的原作者原文，尚未声称通过真实科研任务和提供方实测。common 明确限定只处理已有题包；pilot 只能生成参赛解法文件；审查阶段只输出审查结论与证据。

选题、前置证据审查、协议设计、生成参考实现、校准、生成题面六类提示词已删除。没有保存在本项目的旧 wheel、源码包或备用目录里。运行时也通过阶段白名单拒绝这些请求。
