import os

# Tests expect fixed local times, so pin the time zone before sbautosave is imported.
os.environ["SB_TZ"] = "Europe/Kyiv"
