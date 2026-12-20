# 实录工程

在 First100 里提交产品网址，或在已有任务的宣传素材页选择重新生成。系统从实录提取产品画面制作场景篇和品牌篇，并把连续网页操作剪入操作篇。在可编辑工程中修改 project.json 后，使用安装 NumPy 和 Playwright 的 Python 运行 `python render_trio.py .`。需要本地 Chrome 或 Chromium、ffmpeg 和 ffprobe。

独立使用时，录制干净浏览器的产品页面，导出为同目录的 capture.mp4，30 fps，推荐 1056×1140，去掉等待和无关页面。用以下字段建立 project.json。

- brand 为短品牌名，images 为从实录提取的本地 JPG 文件名数组，recording 为实际录到的操作说明。场景篇和品牌篇用 images 作为动态图形素材。
- clips 按顺序列出片段。first 是录屏中起始帧号，从零开始，frames 是帧数，point 是焦点相对宽高的坐标。kind 区分 type、click、style、browse、choose、generate、result、detail、scroll、explore。label 写具体操作或观察结果。只有亲眼核实的生成成图才标为 result。
- films 包含三组，每组的 lines 是五句短字幕。默认 mode 依次为 motion、live、motion。motion 使用五个各 3 秒的动态图形镜头，shots 为五个 images 下标；live 使用 cuts 和 marks 剪辑录屏。marks 为六个递增整数，第一帧 0，结束帧 450，操作篇可用 [0,112,202,270,326,450]。
- 每组 cuts 对应连续的剪辑点。每项给出 clip（素材下标）、start（含起始帧）、end（不含结束帧）、cue（字幕下标）。一条字幕可覆盖多个连续剪辑点。第一个 start 为 0，最后一个 end 为 450，中间无重叠、无空档。每个镜头默认完整播放选中片段，按时长变速。用可选的 in 和 out 指定片段内相对入点与出点，取值从 0 到 1。

查看导出文件，核实三条各 15 秒、画面焦点可见、字幕与画面一致。工程含未叠加宣传字幕的操作录屏，分享前复核画面。
