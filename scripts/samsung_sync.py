"""HomeDroid, Alpine Linux. Run a trusted local copy outside the data checkout."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import urllib.request

import sync_uust_schedule as sync


def read_week(week):
    rows = sync.fetch_schedule_isu(urllib.request.build_opener(), week)
    if not rows or any(not r['subject'] or not 1 <= r['day'] <= 6 or
                       r['pair'] not in sync.PAIR_TIMES for r in rows):
        raise ValueError(f'Некорректная неделя {week}')
    return rows


def main():
    repo = Path(__file__).resolve().parent.parent / 'repo'

    def git(*args):
        subprocess.run(['git', *args], cwd=repo, check=True, timeout=120)

    git('fetch', '--depth=1', '--filter=blob:none', 'origin', 'main')
    git('checkout', '-f', '-B', 'main', 'FETCH_HEAD')
    with ThreadPoolExecutor(max_workers=4) as pool:
        weeks = dict(zip(range(1, 18), pool.map(read_week, range(1, 18))))
    sync.sync_all(schedule_only=True, isu_weeks=weeks, root_dir=repo)
    git('add', 'src/data/schedule.json', 'public/data/schedule.json',
        'android/app/src/main/assets/schedule.json')
    git('-c', 'user.name=Study Room Samsung', '-c', 'user.email=luwili@users.noreply.github.com',
        'commit', '-m', 'chore(sync): ИСУ ПОНБ-УП-304С через Samsung')
    git('push', 'origin', 'HEAD:main')


if __name__ == '__main__':
    main()
