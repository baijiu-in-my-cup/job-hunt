import pathlib

from dotenv import load_dotenv

# AI: 工作区固定在用户目录，与安装形态、仓库位置、当前目录都无关
WORKSPACE_HOME = pathlib.Path.home() / ".job-hunt-workflow"

load_dotenv(WORKSPACE_HOME / ".env")
