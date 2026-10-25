import os, sys, uvicorn
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.main import app  # noqa: E402

if __name__ == "__main__":
    # 只监听本机回环：入口一律走 Nginx 反代（443），公网无需也无法直连后端
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
