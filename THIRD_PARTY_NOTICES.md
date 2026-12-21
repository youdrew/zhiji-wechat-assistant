# 知己微信助手 · Zhiji WeChat Assistant 第三方来源与许可证

本项目本体采用 [Apache-2.0](LICENSE)。知己微信助手基于 [WechatVibe](https://github.com/tswawa/WechatVibe) 修改开发；两者均为独立项目，与微信、腾讯、Laya 或以下上游项目不存在官方隶属或背书关系。本文件说明当前使用的组件及保留的历史来源；传递依赖仍以各自附带的许可证为准。

## 内嵌 Laya 源码

历史版本 `electron/laya/` 中的 `types.ts`、`pyjson.ts`、`tokenizer.ts`、`questions.ts`、`prompt.ts`、`calibration.ts` 和 `agent.ts` 来自 [mizchi/laya-mlx](https://github.com/mizchi/laya-mlx) 的 `web/packages/laya-web/src`，提交 `dc3aa6b150cb861d0788fbd421cfd1303de4ed57`。上游采用 Apache-2.0；原有完整条款和声明保留为 [Laya LICENSE](licenses/Laya-Apache-2.0.txt) 与 [Laya NOTICE](licenses/Laya-NOTICE.txt)。历史适配吸收了 nizitao 的 [PR #26](https://github.com/tswawa/WechatVibe/pull/26)，固定提交 `bca5c5ab4258e16340b5a4ecea94d070011853a9` 中的分词缓存与共享 state 编码优化，并补充不可变返回、原文长度限制和生命周期清理。

当前版本已移除上述源码和旧 Laya 分析流水线；此节保留来源与贡献说明，不表示安装包仍提供 Laya 本地分析。

## Agent 会话引擎与界面组件

Agent 讨论由用户本机安装的 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（MIT，已验证 `0.2.2-rc.1`）运行；知己通过其 ACP 接口启动和续接会话，安装包不携带 DeepSeek Harness 的程序或源码。此前使用的 OpenCode `v1.18.34` 引擎和 SDK 已移除。

`plugins/kyf.advisor/ui-src/vendor/opencode/` 的 Markdown 流式投影、消息文本读取、TextShimmer 与 SessionRetry 来自 [anomalyco/opencode](https://github.com/anomalyco/opencode) 固定提交 `e9f8a210b9e2b1e13d375b84906069886eb3b767` 的 `packages/session-ui` 和 `packages/ui`，MIT 完整许可证见 [licenses/OpenCode-MIT.txt](licenses/OpenCode-MIT.txt)；SessionRetry 的主题、翻译与状态类型经过局部适配。它们编译为独立面板组件，不引入上游全局主题或编程工作区。编译依赖 Solid、Marked、Remend 和 DOMPurify，实际许可证保留在对应 npm 包及构建输出中。

## 分析模型

源码和首版安装包**不含生成模型权重**。历史版本曾使用 [mizchi/laya-multilingual-onnx](https://huggingface.co/mizchi/laya-multilingual-onnx) revision `d9d003d543e63d6d3375c21d44624136bd1e0bad`；该模型声明 Apache-2.0，模型卡说明它是独立移植，并非 Convai Innovations 官方发布。当前版本不再附带其下载脚本或模型文件，生成式分析由用户配置的模型服务提供。

可选的本机判断使用 [Supersonic Labs 的 Julia-1](https://huggingface.co/SupersonicLabs/Julia-1)，原作者模型卡明确声明模型产物采用 Apache-2.0；完整条款保留为 [Julia-1 Apache-2.0](licenses/Julia-1-Apache-2.0.txt)。实际下载为 `ggml-org/Julia-1-GGUF` 的 `Julia-1-Q8_0.gguf`，ModelScope revision `ff2a69b1baac01bbac5b46a2f377103c07fd8cc3`，来源、大小和 SHA-256 由 `scripts/judge-model.json` 固定；权重不随源码或安装包分发，用户按需下载。

判断运行时为 [llama.cpp b12032](https://github.com/ggml-org/llama.cpp/tree/b12032) 的 Windows x64 CPU 构建，固定归档与文件哈希见 `scripts/judge-runtime.json`。本项目构建时仅复制已核对的运行时闭包，并保留 [llama.cpp MIT](licenses/llama.cpp-MIT.txt) 与 [LLVM OpenMP Apache-2.0 及例外](licenses/LLVM-OpenMP-Apache-2.0.txt)；安装版中实际包含的文件仍须与构建清单一致。此判断资源不提供生成式聊天，也不构成其对私人聊天判断质量已经验收的声明。

## 运行依赖

自我剖析的本地语义检索按需下载 **BAAI BGE-small-zh-v1.5**（MIT，约 24M 参数、512 维）。权重来自 [Xenova ONNX 国内镜像](https://modelscope.cn/models/Xenova/bge-small-zh-v1.5)，固定 ModelScope revision `313386ad7ffad360a4870fd1910f8ecaf1a05151`；原模型与使用方式见 [BGE 官方文档](https://bge-model.com/bge/bge_v1_v1.5.html)。来源、字节数及 SHA-256 固定于 `scripts/embedding-model.json`。源码和便携包不含模型权重，首次建库将其下载到本机 `.local/core/embeddings/`，保留模型卡；上游 MIT 原文与署名另见 [licenses/BGE-MIT.txt](licenses/BGE-MIT.txt)。下载和重定向只允许指定的国内 ModelScope 地址，不回退至 Hugging Face。推理复用下列 ONNX Runtime 与分词器依赖，分词器从本机文件初始化。

| 组件 | 锁定版本 | 许可证与保留位置 |
| --- | --- | --- |
| `@huggingface/tokenizers` | 0.2.0 | Apache-2.0；安装包内 `LICENSE` |
| `@anthropic-ai/sdk` | 0.128.0 | MIT；安装包内 `LICENSE`，用于 Anthropic 兼容接口 |
| `@google/genai` | 2.24.0 | Apache-2.0；安装包内 `LICENSE`，用于 Gemini 兼容接口 |
| `openai` | 7.23.0 | Apache-2.0；安装包内 `LICENSE`，用于 Responses 和 Chat Completions 接口 |
| `ollama` | 0.6.3 | MIT；安装包内 `LICENSE`，用于 Ollama 接口 |
| `onnxruntime-node` / `onnxruntime-common` | 1.30.0 | MIT；上游 [LICENSE](https://github.com/microsoft/onnxruntime/blob/v1.30.0/LICENSE)，全文见下文 |
| `tsx` | 4.23.15 | MIT；安装包内 `LICENSE` |
| `undici` | 7.29.1 | MIT；安装包内 `LICENSE`，用于应用内更新的 HTTP 代理连接 |
| Electron | 44.4.3 | MIT 及 Chromium 第三方条款；便携目录内 `LICENSE.electron.txt`、`LICENSES.chromium.html` |
| Electron Builder | 26.15.3 | MIT；仅构建期使用，安装包内 `LICENSE` |
| TypeScript / `@types/node` | 7.0.2 / 26.6.2 | Apache-2.0 / MIT；仅开发期使用，安装包内许可证 |
| Node.js | 24.11.1 | Node.js 及其第三方条款；源码保留 [完整许可证](licenses/node-LICENSE-24.11.1.txt)，便携版复制到 `resources/client/runtime/node/LICENSE` |
| Python | 3.14 | PSF License；便携版复制基础运行时的 `LICENSE.txt` |
| Microsoft Visual C++ Runtime | 14.44.35211.0，Windows x64 release | 微软专有组件；保留[原始运行库许可](licenses/Microsoft-Visual-Cpp-Runtime-2015-2022.rtf)及[独立声明](licenses/Microsoft-Visual-Cpp-Runtime-NOTICE.md)，不适用本项目 Apache-2.0；固定来源与文件哈希见 [msvc-runtime.json](scripts/msvc-runtime.json) |
| `wechatauto-replica` | 1.2.2.6 | Apache-2.0；安装发行包 `wechatauto_replica-1.2.2.6.dist-info/licenses/LICENSE` |

`pywin32` wheel 随附的 `pythonwin/mfc140u.dll`（14.44.35211.0）同属 Microsoft release 组件，按上述微软条款提供；`pywin32` 自身的 PSF 许可不替代该 DLL 的微软条款。[VS2022 REDIST 列表](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)列明 MFC release 再分发范围。

完整 Python 版本集合见 [python-requirements.lock.txt](python-requirements.lock.txt)，Node 直接及传递版本见 [package-lock.json](package-lock.json)。读取层的来源说明见 [native-reader/THIRD_PARTY_NOTICES.md](native-reader/THIRD_PARTY_NOTICES.md)。便携构建只复制所需的 Python 包与 Node 包闭包，并保留包内实际附带的许可文件；它不复制整个开发环境。

`wechatauto-replica` 声明的 `winsdk`、`pyautogui` 未安装，属于未启用的可选 GUI 路径；读取依赖与来源声明继续保留。免费版不含微信发送插件、发送 SDK 或执行器，不会操作微信发送。当前生成式分析使用用户配置的模型服务，所需聊天片段及有限媒体图像会发送到该地址；旧 Laya 分析已停用。

发行构建将固定的微软 release DLL 放入应用自己的 Node、Python、判断运行时及原生模块目录，不安装系统级 Redistributable。开发者用 `scripts/setup-msvc-runtime.py` 从具备相应许可的 VS2022 Community CRT，或显式提供的同一官方静态解包目录准备输入；只接受清单中的版本和哈希。原始 RTF 单独在安装时展示，项目 Apache-2.0 不替代微软组件条款。

## 本地媒体解码（Know Your Friends，2026-10-10 新增）

- `Pillow 12.0.0` 用于图像缩放，MIT-CMU，保留发行包中的许可。
- `opencv-python 4.13.0.90` 是既有锁定依赖，外部聊天导入使用其 `cv2` 接口读取录屏和提取证据画面。发行元数据声明 Apache 2.0；实际发行包中，OpenCV 二进制采用 Apache-2.0，Python 包装器的 `LICENSE.txt` 为 MIT。须保留 `opencv_python-4.13.0.90.dist-info/LICENSE.txt` 与 `opencv_python-4.13.0.90.dist-info/LICENSE-3RD-PARTY.txt`；后者还包含二进制所用其他组件的条款，不能全部用包装器或本项目许可证替代。上述文件名与内容已核对本机安装发行包，版本记录见 [python-requirements.lock.txt](python-requirements.lock.txt)。其中 `opencv_videoio_ffmpeg4130_64.dll` 有独立 FFmpeg／编解码依赖，官方对应源归档、脚本与许可闭包按精确提交和哈希随包提供，见 [opencv-ffmpeg-runtime.json](scripts/opencv-ffmpeg-runtime.json)。
- [`silk-python 0.2.8`](https://pypi.org/project/silk-python/0.2.8/) 提供 `pysilk` 流式音频解码接口；发行元数据声明 BSD，包装项目来源为 [synodriver/pysilk](https://github.com/synodriver/pysilk)。其微信 SILK 适配来源为 `kn007/silk-v3-decoder`，上游子模块固定提交 `507be6bca8ce1fb977a061481f1d79e8c610e309`；MIT 原文保留在 [silk-v3-decoder-MIT.txt](licenses/silk-v3-decoder-MIT.txt)，Skype SILK 源码中的版权和 BSD 条款保留在 [Skype-SILK-BSD.txt](licenses/Skype-SILK-BSD.txt)。包装发行包未附独立 LICENSE，发布时仍须核对上游完整授权与二进制组成，不以本项目 Apache-2.0 覆盖第三方代码。
- [`imageio-ffmpeg 0.6.0`](https://github.com/imageio/imageio-ffmpeg/tree/v0.6.0) 是 BSD-2-Clause 包装器，条款见 [imageio-ffmpeg-BSD.txt](licenses/imageio-ffmpeg-BSD.txt)。免费发行包不复制其 wheel 内的 Gyan GPL 程序；改用本项目从官方签名 FFmpeg 7.1 源码编译的独立 LGPL 2.1-or-later 程序。完整条款见 [FFmpeg-LGPL-2.1.txt](licenses/FFmpeg-LGPL-2.1.txt)，固定身份见 [ffmpeg-runtime.json](scripts/ffmpeg-runtime.json)。包装器的安装副本仅调整程序映射并附修改记录。源码开发者自行安装的原 wheel 仍按其实际程序与各自许可使用，不等同于本项目发行包。

FFmpeg CLI 的精确源码、分离签名、公钥、构建脚本、配置输出及运行库许可随安装包位于 `resources/client/runtime/ffmpeg/`；源码仓库也保留 [BUILD-INFO.md](https://github.com/youdrew/zhiji-wechat-assistant/blob/main/scripts/ffmpeg-runtime-resources/BUILD-INFO.md)。OpenCV 插件的独立对应源码与构建材料位于 `resources/client/runtime/ffmpeg-opencv/`，来源说明见 [SOURCES.md](https://github.com/youdrew/zhiji-wechat-assistant/blob/main/scripts/opencv-ffmpeg-runtime-resources/SOURCES.md)，不以 CLI 源码替代该插件来源。发行者先按固定配方构建 CLI，再使用 `scripts/setup-media-runtimes.py --ffmpeg-exe <程序> --ffmpeg-source <原始源码归档>` 准备按哈希验证的交付闭包。第三方源归档内部的文档和原始许可保留，项目本机文档不随包交付。

`bridge/media_keys.py` 的限定配置指针读取方法适配自 [julibeian/wechat-local-exporter](https://github.com/julibeian/wechat-local-exporter) 1.6.0 的 `src/wechat_exporter/media.py`；表情缓存的完整 UIN 读取与密钥派生规则参考其 [1.6.1 源码](https://github.com/julibeian/wechat-local-exporter/blob/50b79147a16f3d3510c07bc54da1bba5387152a9/src/wechat_exporter/media.py)。原作者 Copyright (c) 2026 julibeian，MIT 原文保留在 [wechat-exporter-MIT.txt](licenses/wechat-exporter-MIT.txt)。适配增加当前账号和进程归属验证、读取范围限制及内存缓存；运行时不依赖旧导出工程。

本项目媒体适配、缓存、界面和 AI 上下文新增代码仍采用 Apache-2.0，并保留上述第三方许可。真实聊天和私人媒体不随源码分发。

## 量表与题库

自我剖析使用的 IPIP 题项由[上游许可说明](https://ipip.ori.org/newPermission.htm)置于公有领域，可用于商业或非商业目的。本项目的译文、检索提示与基于聊天的适配不代表上游验证了这些使用方式。8values 的固定来源、MIT 许可、翻译和计分适配见下文。

依恋时间线使用本项目自行编写的 8 项聊天行为观察规则，按情境整理本人表达和互动方式。结果仅供回顾，未经心理测量验证。本版不提供 ECR-RS 问卷或其译文，也不授予相关题库的转载或再许可权。可参阅 [ECR-RS 作者说明](https://labs.psychology.illinois.edu/~rcfraley/measures/relstructures.htm)。

## README 演示头像

历史 README 演示图中的头像来自 Lisa Wischofsky 的 [Adventurer](https://www.dicebear.com/styles/adventurer/) 插画，采用 [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/)（CC BY 4.0）。演示通过 DiceBear 组合角色、调整配色，并在应用截图中缩放展示。人物、对白及分析数值为虚构演示；本版不再附带这些图片，历史素材仍保留原署名与许可，不适用本项目代码的 Apache-2.0。

## ONNX Runtime 的 MIT 许可证

`onnxruntime-node` 与 `onnxruntime-common` 的 npm 包内未见独立 LICENSE 文件，故保留其上游 MIT 全文：

```text
MIT License

Copyright (c) Microsoft Corporation

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Skill Package Metadata Parser

PyYAML is used only for safe parsing of skill metadata. It is distributed under
the MIT license. Python-tag constructors, YAML anchors and aliases are rejected.
Imported skill package licenses are retained with each fixed package version.

## 8values political questionnaire

The self-analysis political timeline uses 54 questions affecting the economic or civil-liberty
axes from [8values](https://github.com/8values/8values.github.io), revision
`3971ed8bc0c3dda18f9b001013327f382343b74f`. Original English items, numbering and weights are
retained in `plugins/kyf.self-analysis/backend/8values.json`. Chinese translations and search
terms were added by this project. Scores with missing evidence use the documented coverage
threshold and answered-weight normalization; no diplomacy/society score or ideology match
from 8values is generated.

Copyright (c) 2020 8values. Distributed under the MIT License; the complete notice is retained
in [licenses/8values-LICENSE.txt](licenses/8values-LICENSE.txt).

## 上游贡献者署名

<details>
<summary>继承的上游贡献者署名</summary>

以下保留上游 README 的具体贡献说明。链接中的 Issue 和 PR 均属于 WechatVibe；其中“本版”指所引用的上游版本，不表示这些贡献者参与了知己微信助手的独立维护。

- 感谢 [china-luo](https://github.com/china-luo) 在 [Issue #1](https://github.com/tswawa/WechatVibe/issues/1) 中反馈 Windows 微信 4.1.15.13 的聊天记录读取异常，并提出对非字符串消息类型进行兼容转换的建议。
- 感谢 [Li Xiang](https://github.com/Misaka1008611) 反馈微信数据库密钥不完整、反复读取的问题，并提供排查信息，帮助定位读取兼容性问题。
- 感谢 [luo785859020（小闹一起）](https://github.com/luo785859020) 通过 [PR #3](https://github.com/tswawa/WechatVibe/pull/3) 和 [PR #4](https://github.com/tswawa/WechatVibe/pull/4) 改进源码模型下载、Python 环境选择与验证流程，并完成后端职责分层。
- 感谢 [morticuke](https://github.com/morticuke) 在 [Issue #5](https://github.com/tswawa/WechatVibe/issues/5) 中提供 Windows MIME 映射异常的排查过程和修复建议。
- 感谢 [Dl1447（Geekline）](https://github.com/Dl1447) 通过 [PR #12](https://github.com/tswawa/WechatVibe/pull/12) 修复选中首个会话后无法继续添加会话的问题。
- 感谢 [silicon-sbt](https://github.com/silicon-sbt) 通过 [PR #13](https://github.com/tswawa/WechatVibe/pull/13) 改进 API 消息标签的批量结果对应。
- 感谢 [silicon-sbt](https://github.com/silicon-sbt) 通过 [PR #10](https://github.com/tswawa/WechatVibe/pull/10)、[PR #18](https://github.com/tswawa/WechatVibe/pull/18)、[PR #19](https://github.com/tswawa/WechatVibe/pull/19)、[PR #20](https://github.com/tswawa/WechatVibe/pull/20) 和 [PR #21](https://github.com/tswawa/WechatVibe/pull/21) 加入本地多路并行分析、过滤服务号与系统会话、一键添加全部会话、只读的整账号分析进度与耗时，以及后台分析开关。
- 感谢 [Ch1cken-1145（Ch1cken_#）](https://github.com/Ch1cken-1145) 通过 [PR #16](https://github.com/tswawa/WechatVibe/pull/16) 加入手动设置微信聊天记录路径的功能。
- 感谢 [LianYu-Ya](https://github.com/LianYu-Ya) 在 [Issue #14](https://github.com/tswawa/WechatVibe/issues/14) 中反馈自部署模型批量标签格式错误、只返回一条的问题。
- 感谢 [nizitao](https://github.com/nizitao) 通过 [PR #26](https://github.com/tswawa/WechatVibe/pull/26) 贡献重复分词优化，并在 [PR #33](https://github.com/tswawa/WechatVibe/pull/33) 中继续整理改进建议。本版采用此前 #26 中的编码缓存、共享状态编码及等价文本处理，减少重复分词计算。
- 感谢 [wzzzzzzzh](https://github.com/wzzzzzzzh) 通过 [PR #27](https://github.com/tswawa/WechatVibe/pull/27)、[PR #28](https://github.com/tswawa/WechatVibe/pull/28)、[Issue #30](https://github.com/tswawa/WechatVibe/issues/30) 和 [PR #32](https://github.com/tswawa/WechatVibe/pull/32) 贡献换行整理、账号查询提速及读取诊断。本版以等价实现采用扫描预算调整方案，改善部分较大微信进程因旧预算不足而持续未就绪的问题。
- 感谢 [silicon-sbt](https://github.com/silicon-sbt) 通过 [PR #31](https://github.com/tswawa/WechatVibe/pull/31) 提供累计分析状态异常的定位、最小复现和回归测试，帮助修复情绪证据缺失导致的分析中断，并提供读取问题的独立核对与测试反馈。
- 感谢 [Berge520](https://github.com/Berge520) 通过 [Issue #24](https://github.com/tswawa/WechatVibe/issues/24) 反馈会话管理与分析恢复问题。

</details>
