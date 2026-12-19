"""Disposable local browser fixture; never starts AI workers."""
from pathlib import Path
import os
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import uvicorn
from core.project_manager import ProjectManager
from core.kanban import KanbanBoard
from dashboard.api import create_app

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="council-browser-") as temp:
        root=Path(temp)/"source";root.mkdir()
        os.environ["COUNCIL_STATE_ROOT"]=str(Path(temp)/"state")
        os.environ["OPENROUTER_API_KEY"]="YOUR_OPENROUTER_API_KEY"
        ProjectManager(root).create_project("browser-demo","Fixture","No live calls")
        board=KanbanBoard(root/"projects/master")
        board.add_task("Drag this task",project="browser-demo")
        board.add_task("<img src=x onerror=window.injected=true>",project="browser-demo")
        uvicorn.run(create_app(root,run_worker=False),host="127.0.0.1",port=8099,log_level="warning")
