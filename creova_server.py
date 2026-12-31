import os
import uvicorn

if __name__ == "__main__":
    port = int(os.getenv("CREOVA_PORT", os.getenv("PORT", "8000")))
    reload_enabled = os.getenv("CREOVA_RELOAD", "1") == "1" and not os.getenv("RENDER")
    uvicorn.run("creova.api:app", host="0.0.0.0", port=port, reload=reload_enabled)
