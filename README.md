# Abstract Softbound Body

这个包把你上传的三份素材都接进流程里：

- `/mnt/data/1Z4A2000.png`：只作为**初始体量种子**，会被强模糊和重新映射，不保留可识别性别信息。
- `/mnt/data/IMG_9352.jpg`：提取为蕾丝的 `opacity / height / ao / normal`。
- `/mnt/data/郑晴愉painting.pdf`：提取颜色和笔触边缘，作为整体的绘画性风格来源。

## 文件

- `build_assets.py`：预处理脚本
- `index.html`：Three.js 单文件原型
- `generated/*`：预处理输出

## 运行

先执行：

```bash
python build_assets.py
```

再在当前目录启动静态服务器，例如：

```bash
python -m http.server 8000
```

打开 `http://localhost:8000/index.html`

## 当前交互

- 拖拽：压痕 / 回弹 / 肉块挤压感
- 双击：清空压力
- 蕾丝带会随压力平均值提升张力

## 下一步建议

1. 把 TubeGeometry 换成真正的 ribbon mesh，蕾丝会更像布带。
2. 给 body 加一个 pressure RT，能做更持续的勒痕残留。
3. 用物理 spline 更新 band 路径，可做更明显的“收紧”。
