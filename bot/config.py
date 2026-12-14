import os

from dotenv import load_dotenv

load_dotenv()

VK_TOKEN = os.getenv("VK_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "menu.db")
