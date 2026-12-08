#!/usr/bin/env bash
# 07-12: the OCR worker's environment with the authors' SDK 1.0.6 (released 07-12: PP-DocLayoutV4 the default layout
# model, paddlex>=3.8), every other package at prodenv's version, and the V4 weights from Paddle's official URL. For a
# measurement against prodenv (SDK 1.0.5, PP-DocLayoutV3); production is not touched.
set -euo pipefail
O=/srv/daylex/experiments/vert-20261127/ocr
E=/srv/daylex/experiments/vert-20261127/fidelity/engines
UV=/home/trainer/.local/bin/uv
V=$E/sdk106env
grep -viE '^(minicpm-ocr|paddleocr|paddlex|page-ocr)[=@ ]' $O/prodenv.freeze.txt | grep -v '^-e ' > $E/sdk106.constraints.txt
rm -rf $V
$UV venv --quiet --python "$($UV python find 3.13)" $V
$UV pip install --python $V/bin/python --constraint $E/sdk106.constraints.txt \
  paddlepaddle==3.3.1 'minicpm-ocr[layout,upright]==1.0.6' 'paddlex>=3.8.0' paddleocr fastapi uvicorn httpx
$UV pip freeze --python $V/bin/python > $E/sdk106env.freeze.txt
$UV pip check --python $V/bin/python || true
diff <(sort $O/prodenv.freeze.txt) <(sort $E/sdk106env.freeze.txt) || true

L=/srv/daylex/experiments/vert-20261127/fidelity/engines/layout-v4
mkdir -p $L
if [[ ! -f $L/PP-DocLayoutV4_infer/inference.pdiparams ]]; then
  curl -fsSL -o $L/PP-DocLayoutV4_infer.tar \
    https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-DocLayoutV4_infer.tar
  tar -xf $L/PP-DocLayoutV4_infer.tar -C $L
fi
sha256sum $L/PP-DocLayoutV4_infer.tar
ls -la $L/PP-DocLayoutV4_infer
$V/bin/python -c "import minicpmvocr; print('sdk', minicpmvocr.__version__)"
echo sdk106-ok
