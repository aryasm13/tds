import math
import os

import gradio as gr

try:  # ZeroGPU Spaces need at least one @spaces.GPU function; calc itself runs on CPU
    import spaces

    @spaces.GPU(duration=5)
    def _warmup():
        return True
except ImportError:
    pass


def calc(nums: str) -> dict:
    n = [float(x) for x in nums.replace(" ", "").split(",") if x]
    return {"code": os.environ.get("TDS_CODE", "TDSH-XXXXXX")  # set as a Space variable, "count_even": math.floor(sum(1 for x in n if x == int(x) and int(x) % 2 == 0))}


gr.Interface(fn=calc, inputs="text", outputs="json", api_name="calc").launch()
