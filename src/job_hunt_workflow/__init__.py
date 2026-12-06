import os
import sys

from dotenv import load_dotenv
from loguru import logger

load_dotenv()
# AI: loguru 默认级别 DEBUG，开发/正式环境要分开控制日志量
logger.remove()
logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
