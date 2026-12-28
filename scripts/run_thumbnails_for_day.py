import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.thumbnails.thumbnail_studio import build_all_thumbnails_for_day

p = argparse.ArgumentParser()
p.add_argument("--episode", type=int, default=1)
p.add_argument("--line1", type=str, default=None)
p.add_argument("--line2", type=str, default=None)
p.add_argument("--a-line1", type=str, default=None)
p.add_argument("--a-line2", type=str, default=None)
p.add_argument("--s5-line1", type=str, default=None)
p.add_argument("--s5-line2", type=str, default=None)
a = p.parse_args()

prev = build_all_thumbnails_for_day(
    episode_num=a.episode,
    hero_override=(a.line1, a.line2) if (a.line1 and a.line2) else None,
    split_override=(a.a_line1, a.a_line2) if (a.a_line1 and a.a_line2) else None,
    short5_override=(a.s5_line1, a.s5_line2) if (a.s5_line1 and a.s5_line2) else None,
)
subprocess.run(["open", str(prev)])
