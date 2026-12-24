#!/usr/bin/env python3
"""Синхронизация расписания группы ПОНБ-УП-304С и объявлений ИСУ.

Режим --schedule-only получает только пары через публичный API «Расписание УУНиТ».
"""

import sys
import os
import json
import ssl
import subprocess
import re
import html
import urllib.request
import urllib.parse
import http.cookiejar
from datetime import datetime, timezone, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

GROUP_ID = 13799
SEMESTER_ID = 241
SEMESTER_START = datetime(2026, 9, 1)
UFA_TZ = timezone(timedelta(hours=5))

SUBJECT_MAP = {
    'Основы финансовой грамотности': 'fin-gramotnost',
    'Специальная профессиональная подготовка': 'spec-podgotovka',
    'Финансовое право': 'fin-pravo',
    'Гражданское право (часть 2)': 'grazhd-pravo-2',
    'Уголовно-процессуальное право (уголовный процесс)': 'ugolov-proc',
    'Административный судебный процесс': 'admin-proc',
    'Общая физическая подготовка': 'ofp',
    'Экологическое право': 'eco-pravo',
    'Уголовное право (особенная часть)': 'ugolov-pravo-osob',
    'Гражданское процессуальное право (гражданский процесс)': 'grazhd-proc',
    'Международное право': 'int-pravo',
    'Экономические основы бизнеса': 'econ-biz',
    'Судебная медицина и психиатрия': 'sudeb-med',
}

WEEKDAYS = [
    (1, 'Понедельник'),
    (2, 'Вторник'),
    (3, 'Среда'),
    (4, 'Четверг'),
    (5, 'Пятница'),
    (6, 'Суббота'),
]

BELL_SCHEDULE = [
    {
        "pair": 1,
        "shift": 1,
        "shiftPair": 1,
        "label": "1 ПАРА",
        "timeStart": "08:00",
        "timeEnd": "09:20",
        "break": "10 минут"
    },
    {
        "pair": 2,
        "shift": 1,
        "shiftPair": 2,
        "label": "2 ПАРА",
        "timeStart": "09:30",
        "timeEnd": "10:50",
        "break": "20 минут"
    },
    {
        "pair": 3,
        "shift": 1,
        "shiftPair": 3,
        "label": "3 ПАРА",
        "timeStart": "11:10",
        "timeEnd": "12:30",
        "break": "10 минут"
    },
    {
        "pair": 4,
        "shift": 1,
        "shiftPair": 4,
        "label": "4 ПАРА",
        "timeStart": "12:40",
        "timeEnd": "14:00",
        "break": "10 минут"
    },
    {
        "pair": 5,
        "shift": 2,
        "shiftPair": 1,
        "label": "1 ПАРА (2 смена)",
        "timeStart": "14:10",
        "timeEnd": "15:30",
        "break": "10 минут"
    },
    {
        "pair": 6,
        "shift": 2,
        "shiftPair": 2,
        "label": "2 ПАРА (2 смена)",
        "timeStart": "15:40",
        "timeEnd": "17:00",
        "break": "20 минут"
    },
    {
        "pair": 7,
        "shift": 2,
        "shiftPair": 3,
        "label": "3 ПАРА (2 смена)",
        "timeStart": "17:20",
        "timeEnd": "18:40",
        "break": "10 минут"
    },
    {
        "pair": 8,
        "shift": 2,
        "shiftPair": 4,
        "label": "4 ПАРА (2 смена)",
        "timeStart": "18:50",
        "timeEnd": "20:10",
        "break": "10 минут"
    },
    {
        "pair": 9,
        "shift": 2,
        "shiftPair": 5,
        "label": "5 ПАРА (2 смена)",
        "timeStart": "20:20",
        "timeEnd": "21:40",
        "break": ""
    }
]

PAIR_TIMES = {
    1: ("08:00", "09:20"),
    2: ("09:30", "10:50"),
    3: ("11:10", "12:30"),
    4: ("12:40", "14:00"),
    5: ("14:10", "15:30"),
    6: ("15:40", "17:00"),
    7: ("17:20", "18:40"),
    8: ("18:50", "20:10"),
    9: ("20:20", "21:40")
}

def get_credentials():
    login = os.environ.get('ISU_LOGIN')
    password = os.environ.get('ISU_PASSWORD')
    if login and password:
        return login.strip(), password.strip()
    
    cred_file = Path(__file__).resolve().parent.parent / 'private-data' / 'isu_credentials.json'
    if cred_file.exists():
        try:
            with open(cred_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get('login', '').strip(), data.get('password', '').strip()
        except Exception:
            pass
    return None, None

def calculate_current_week():
    now_ufa = datetime.now(UFA_TZ)
    monday_start = SEMESTER_START.replace(tzinfo=UFA_TZ) - timedelta(days=SEMESTER_START.weekday())
    
    if now_ufa.weekday() == 6 and now_ufa.hour >= 12:
        target_date = now_ufa + timedelta(days=1)
    else:
        target_date = now_ufa
        
    current_monday = target_date - timedelta(days=target_date.weekday())
    current_monday = current_monday.replace(hour=0, minute=0, second=0, microsecond=0)
    diff_days = (current_monday - monday_start).days
    return min(17, max(1, diff_days // 7 + 1))

def create_opener():
    ctx = ssl.create_default_context()
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cj),
        urllib.request.HTTPSHandler(context=ctx)
    )

def authenticate_isu(opener, login, password):
    """Выполняет вход в личный кабинет ИСУ УУНиТ."""
    req1 = urllib.request.Request(
        "https://isu.uust.ru/login/",
        headers={"User-Agent": "Mozilla/5.0"}
    )
    html1 = opener.open(req1, timeout=6).read().decode('utf-8')
    form_num_match = re.search(r"name=[\"']form_num[\"']\s+value=[\"']([^\"']+)[\"']", html1)
    if not form_num_match:
        raise RuntimeError("Не удалось получить form_num на странице логина ИСУ")
    form_num = form_num_match.group(1)

    login_data = urllib.parse.urlencode({
        "form_num": form_num,
        "login": login,
        "password": password
    }).encode('utf-8')

    opener.open(urllib.request.Request(
        "https://isu.uust.ru/login/",
        data=login_data,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://isu.uust.ru/login/",
            "Content-Type": "application/x-www-form-urlencoded"
        }
    ), timeout=6)

def fetch_schedule_isu(opener, target_week):
    """Запрашивает расписание занятий группы ПОНБ-УП-304С из ИСУ."""
    post_data = urllib.parse.urlencode({
        "group_id": GROUP_ID,
        "week": target_week,
        "funct": "group",
        "show_temp": 0
    }).encode('utf-8')

    r = opener.open(urllib.request.Request(
        "https://isu.uust.ru/module/schedule/schedule_2024_script.php",
        data=post_data,
        headers={
            "User-Agent": "Mozilla/5.0",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded"
        }
    ), timeout=8)
    resp_html = r.read().decode('utf-8')

    # Извлекаем все ячейки со вставками расписания вида $('#1_2_group').append('<div>...</div>')
    appends = re.findall(r"\$\('#(\d+)_(\d+)_group'\)\.append\('(.*?)<\\?/div>'\)", resp_html)

    parsed_entries = []
    for pair_str, day_str, content in appends:
        pair_num = int(pair_str)
        day_num = int(day_str)

        inner = re.sub(r'^<div>(?:<br>)?', '', content)

        # Выделяем преподавателя и аудиторию по кнопкам
        teacher = ""
        room = ""
        for btn_m in re.finditer(r"<button[^>]*onclick=[\"'](link_teacher|link_class)\([^\"']*\)[\"'][^>]*>([^<]+)</button>", inner):
            btn_type, btn_val = btn_m.group(1), btn_m.group(2).strip()
            if btn_type == "link_teacher":
                teacher = btn_val
            elif btn_type == "link_class":
                room = btn_val

        # Резервное определение кнопок, если onclick изменился
        if not teacher and not room:
            generic_btns = re.findall(r"<button[^>]*>([^<]+)</button>", inner)
            if len(generic_btns) == 2:
                teacher, room = generic_btns[0].strip(), generic_btns[1].strip()
            elif len(generic_btns) == 1:
                room = generic_btns[0].strip()
        elif not room:
            generic_btns = re.findall(r"<button[^>]*>([^<]+)</button>", inner)
            for gb in generic_btns:
                if gb.strip() != teacher:
                    room = gb.strip()
                    break

        # Название дисциплины идет до первой кнопки
        first_btn_pos = inner.find("<button")
        if first_btn_pos != -1:
            subj_raw = inner[:first_btn_pos]
        else:
            subj_raw = inner

        subj_raw = re.sub(r"<[^>]+>", " ", subj_raw).strip()
        subj_raw = html.unescape(subj_raw)

        # Дополнительные пометки после последней кнопки (например, «КОВОРКИНГ»)
        last_btn_pos = inner.rfind("</button>")
        extra_note = ""
        if last_btn_pos != -1:
            after_btn = inner[last_btn_pos + 9:]
            after_clean = re.sub(r"<[^>]+>", " ", after_btn).strip()
            if after_clean:
                extra_note = html.unescape(after_clean)

        type_m = re.search(r'\(((?:Практика|Лекция|Семинар|Лабораторная|Зач[её]т|Диф\.\s*зач[её]т|Дифференцированный зач[её]т|Консультация|Экзамен)[^()]*(\([^()]*\))?)\)$', subj_raw)
        lesson_type = type_m.group(1).strip() if type_m else "Практика (семинар)"
        subj_title = re.sub(r'\s*\(' + re.escape(lesson_type) + r'\)$', '', subj_raw).strip()

        time_start, time_end = PAIR_TIMES.get(pair_num, ("08:00", "09:20"))
        parsed_entries.append({
            'day': day_num,
            'pair': pair_num,
            'timeStart': time_start,
            'timeEnd': time_end,
            'subject': subj_title,
            'type': lesson_type,
            'teacher': teacher.strip() if teacher else "Преподаватель кафедры",
            'room': room.strip(),
            'extraNote': extra_note.strip()
        })

    return parsed_entries

def fetch_announcements_isu(opener):
    """Синхронизирует официальные объявления института и университета из ИСУ УУНиТ."""
    try:
        home_html = opener.open("https://isu.uust.ru/", timeout=6).read().decode('utf-8', errors='ignore')
    except Exception as e:
        print("Не удалось загрузить главную страницу объявлений ИСУ:", e)
        return []

    idx = home_html.find("Новостная лента студентов")
    if idx == -1:
        return []

    news_block = home_html[idx:idx+9000]
    items = re.findall(r"<li[^>]*>(.*?)</li>", news_block, re.DOTALL)
    
    def parse_item(it):
        link_m = re.search(r"href=[\"'](/viewnews/([a-f0-9]+)/?)[\"']>([^<]+)</a>", it)
        if not link_m:
            return None
        rel_url = link_m.group(1)
        art_hash = link_m.group(2)
        raw_title = html.unescape(link_m.group(3).strip())
        
        date_m = re.search(r"\((\d{2}\.\d{2}\.\d{4})\)", raw_title)
        if date_m:
            pub_date = date_m.group(1)
            title = raw_title.replace(f"({pub_date})", "").strip()
            d, m, y = pub_date.split(".")
            iso_date = f"{y}-{m}-{d}"
        else:
            title = raw_title
            iso_date = datetime.now(UFA_TZ).strftime("%Y-%m-%d")

        img_m = re.search(r"src=[\"'](https://[^\s\"']+)[\"']", it)
        img_url = img_m.group(1) if img_m else ""

        full_url = f"https://isu.uust.ru{rel_url}"
        summary = title
        try:
            art_html = opener.open(full_url, timeout=3).read().decode('utf-8', errors='ignore')
            quote_m = re.search(r"<blockquote>\s*<p>(.*?)</p>\s*</blockquote>", art_html, re.DOTALL)
            if quote_m:
                summary = re.sub(r"<[^>]+>", " ", quote_m.group(1))
            else:
                p_idx = art_html.find("panel-body")
                if p_idx != -1:
                    raw_p = art_html[p_idx+10:p_idx+3500]
                    raw_p = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw_p, flags=re.DOTALL)
                    summary = re.sub(r"<[^>]+>", " ", raw_p)
            summary = html.unescape(summary)
            summary = re.sub(r"\s+", " ", summary).strip()
            summary = re.sub(r"^style=[^\s>]+>\s*", "", summary)
            summary = re.sub(r"^\d{2}\.\d{2}\.\d{4}\s*", "", summary)
            if len(summary) > 280:
                summary = summary[:280].rstrip() + "..."
        except Exception:
            pass

        item_dict = {
            "id": f"ann-isu-{art_hash[:8]}",
            "title": title,
            "content": summary or title,
            "date": iso_date,
            "isPinned": False,
            "author": "Институт / Ректорат УУНиТ",
            "tag": "Институт",
            "url": full_url
        }
        if img_url:
            item_dict["imageUrl"] = img_url

        return item_dict

    with ThreadPoolExecutor(max_workers=5) as pool:
        parsed_items = [res for res in pool.map(parse_item, items[:6]) if res]

    return parsed_items

def fetch_session_data_isu(opener):
    """Синхронизирует экзамены, зачеты и учебный план из личного кабинета ИСУ УУНиТ."""
    try:
        home_html = opener.open("https://isu.uust.ru/", timeout=8).read().decode('utf-8', errors='ignore')
        pv_m = re.search(r'href=[\"\x27](/student_points_view/(\d+)/([a-f0-9]+)/?)[\"\x27]', home_html)
        if not pv_m:
            print("Ссылка на успеваемость не найдена в главном меню ИСУ.")
            return None

        points_rel_url = pv_m.group(1)
        student_id = int(pv_m.group(2))
        student_hex = pv_m.group(3)

        url_handler = 'https://isu.uust.ru/module/contingent/student_points_view_handler.php'
        r_books = opener.open(urllib.request.Request(
            url_handler,
            data=json.dumps({'function': 'get_study_books_new', 'student_isu_person_id': student_id, 'hex': student_hex}).encode('utf-8'),
            headers={'User-Agent': 'Mozilla/5.0', 'Content-Type': 'application/json'}
        ), timeout=8)
        books = json.loads(r_books.read().decode('utf-8'))
        candidates = books.values() if isinstance(books, dict) else books
        active_book = next((b for b in candidates if isinstance(b, dict)
                            and str(b.get('group_id')) == str(GROUP_ID)), None)
        if not active_book:
            print("Учебный план нужной группы не найден; предыдущие данные сохранены.")
            return None

        r_plan = opener.open(urllib.request.Request(
            url_handler,
            data=json.dumps({
                'function': 'get_points_try',
                'study_book': active_book['study_book'],
                'ind_plan': False,
                'student_isu_person_id': student_id,
                'group_id': active_book['group_id'],
                'hex': student_hex
            }).encode('utf-8'),
            headers={'User-Agent': 'Mozilla/5.0', 'Content-Type': 'application/json'}
        ), timeout=8)
        res = json.loads(r_plan.read().decode('utf-8'))

        root_dir = Path(__file__).resolve().parent.parent
        subj_path = root_dir / 'src' / 'data' / 'subjects.json'
        sess_path = root_dir / 'src' / 'data' / 'session.json'

        subjects = []
        if subj_path.exists():
            with open(subj_path, 'r', encoding='utf-8') as f:
                subjects = json.load(f)

        TYPE_NAMES = {
            '3': 'Экзамен',
            '2': 'Зачёт',
            '10': 'РГР',
            '6': 'Диф. зачёт',
            '1': 'Диф. зачёт',
            '4': 'Курсовая работа',
            '5': 'Курсовой проект',
            '7': 'Контрольная работа',
            '17': 'Контрольная работа',
            '15': 'Эссе',
            '9': 'Реферат',
            '16': 'ГИА'
        }

        sem5_items = res.get('plan', {}).get('5', {})
        items = sem5_items.values() if isinstance(sem5_items, dict) else sem5_items

        exams = []
        credits_list = []

        for disc in items:
            if not isinstance(disc, dict):
                continue
            title = (disc.get('subject_study_book') or disc.get('subject') or '').strip()
            if not title:
                continue
            credits_val = disc.get('credits', 0)
            lec = disc.get('lec', 0)
            prc = disc.get('prc', 0)
            slf = disc.get('slf', 0)
            total_hours = disc.get('summaryHoursStudied', lec + prc + slf)

            matched_subj = None
            for s in subjects:
                s_t = s['title'].strip().lower()
                if s_t in title.lower() or title.lower() in s_t:
                    matched_subj = s
                    break

            teacher = matched_subj['teacherName'] if matched_subj else 'Преподаватель кафедры'
            department = matched_subj['departmentName'] if matched_subj else 'Институт права УУНиТ'

            points = disc.get('points', {})
            if isinstance(points, dict):
                for k, v in points.items():
                    if isinstance(v, dict) and v.get('plan'):
                        ctrl_type = TYPE_NAMES.get(str(k), 'Аттестация')

                        entry = {
                            'id': f'sem5-{disc.get("discipline_id", len(exams)+len(credits_list)+1)}-{k}',
                            'disciplineId': disc.get('discipline_id'),
                            'subject': title,
                            'shortSubject': matched_subj['shortTitle'] if matched_subj else title,
                            'subjectId': matched_subj['id'] if matched_subj else None,
                            'controlType': ctrl_type,
                            'credits': credits_val,
                            'hours': {
                                'lectures': lec,
                                'practice': prc,
                                'self': slf,
                                'total': total_hours
                            },
                            'teacher': 'Гиззатуллин Равиль Хасанович (Зав. кафедрой)' if ('эколог' in title.lower() and ctrl_type == 'Экзамен') else ('Ситдикова Гузель Зуфаровна (экзамен, проверка конспектов) / Мусабиров Эмиль Ильдарович (семинары)' if ('уголовное право (особенная часть)' in title.lower() and ctrl_type == 'Экзамен') else teacher),
                            'examNote': 'Может проверить наличие рукописного конспекта лекций' if ('уголовное право (особенная часть)' in title.lower() and ctrl_type == 'Экзамен') else None,
                            'department': department
                        }
                        if ctrl_type == 'Экзамен':
                            exams.append(entry)
                        else:
                            credits_list.append(entry)

        # All semesters overview (общий учебный план группы)
        all_sems = {}
        for s_num in sorted([k for k in res.get('plan', {}).keys() if str(k).isdigit()], key=int):
            s_data = res['plan'][s_num]
            s_items = s_data.values() if isinstance(s_data, dict) else s_data
            disc_list = []
            for d in s_items:
                if not isinstance(d, dict):
                    continue
                d_title = (d.get('subject_study_book') or d.get('subject') or '').strip()
                if not d_title:
                    continue
                pts = d.get('points', {})
                ctrl_list = []
                if isinstance(pts, dict):
                    for pk, pv in pts.items():
                        if isinstance(pv, dict) and pv.get('plan'):
                            c_name = TYPE_NAMES.get(str(pk), f'Тип {pk}')
                            ctrl_list.append(c_name)
                disc_list.append({
                    'title': d_title,
                    'credits': d.get('credits', 0),
                    'controls': ctrl_list
                })
            all_sems[str(s_num)] = disc_list

        if not exams or not credits_list:
            print("Учебный план неполный; предыдущие данные сохранены.")
            return None

        session_data = {
            'group': 'ПОНБ-УП-304С',
            'specialty': '40.05.01 Правовое обеспечение национальной безопасности',
            'specialization': 'Уголовно-правовая',
            'currentSemester': 5,
            'course': 3,
            'academicYear': '2026/2027',
            'lastSyncedAt': datetime.now(UFA_TZ).strftime('%Y-%m-%d %H:%M:%S UTC+5'),
            'currentSession': {
                'title': 'Зимняя экзаменационная сессия 2026/2027 (5 семестр, 3 курс)',
                'examsCount': len(exams),
                'creditsCount': len(credits_list),
                'totalDisciplines': len(exams) + len(credits_list),
                'exams': exams,
                'credits': credits_list
            },
            'allSemesters': all_sems
        }

        with open(sess_path, 'w', encoding='utf-8') as f:
            json.dump(session_data, f, ensure_ascii=False, indent=2)

        # Update subjects.json examType
        updated_any = False
        for s in subjects:
            s_t = s['title'].strip().lower()
            for ex in exams:
                if ex['subject'].strip().lower() in s_t or s_t in ex['subject'].strip().lower():
                    if s.get('examType') != 'Экзамен':
                        s['examType'] = 'Экзамен'
                        updated_any = True
            for cr in credits_list:
                if cr['subject'].strip().lower() in s_t or s_t in cr['subject'].strip().lower():
                    # If it was marked as Exam, but is Credit in semester 5
                    if s.get('examType') != 'Зачёт' and not any(ex['subject'].strip().lower() in s_t for ex in exams):
                        s['examType'] = 'Зачёт'
                        updated_any = True

        if updated_any and subjects:
            with open(subj_path, 'w', encoding='utf-8') as f:
                json.dump(subjects, f, ensure_ascii=False, indent=2)

        print(f"Данные сессии успешно синхронизированы: {len(exams)} экзаменов, {len(credits_list)} зачётов. Сохранено в {sess_path}.")
        return session_data
    except Exception as e:
        print("Ошибка синхронизации сессии из ИСУ УУНиТ:", e)
        return None

def format_room(raw_room, subj_title, extra_note=''):
    if not raw_room:
        res = "Институт права"
    elif 'физическая' in subj_title.lower() or 'уточняется' in raw_room.lower() or 'спорт' in raw_room.lower():
        res = "Спорткомплекс УУНиТ (ул. Заки Валиди, 32 / Уточняется)"
    elif 'актовый зал' in raw_room.lower():
        res = "Актовый зал (Достоевского 131)"
    else:
        m = re.search(r'-\s*([0-9]{2,4}[а-яА-Я]?)\b', raw_room)
        if m:
            res = f"каб. {m.group(1)} (Достоевского 131)"
        else:
            m2 = re.findall(r'\b(\d{3}[а-яА-Я]?)\b', raw_room)
            rooms = [r for r in m2 if r != '131']
            if rooms:
                res = f"каб. {rooms[-1]} (Достоевского 131)"
            else:
                res = raw_room

    if extra_note:
        clean_note = extra_note.strip()
        if clean_note.upper() == 'КОВОРКИНГ':
            res = f"{res} (Коворкинг)"
        elif clean_note:
            res = f"{res} · {clean_note}"
    return res

def build_week_days(w, entries, monday_start):
    week_monday = monday_start + timedelta(weeks=w - 1)
    days_data = []
    for day_id, day_name in WEEKDAYS:
        day_date = week_monday + timedelta(days=day_id - 1)
        day_entries = [e for e in entries if e['day'] == day_id]
        day_entries.sort(key=lambda x: x['pair'])

        pairs = []
        for idx, entry in enumerate(day_entries, start=1):
            subj_title = entry['subject']
            subj_id = SUBJECT_MAP.get(subj_title, 'other')
            extra_note = entry.get('extraNote', '')
            room_str = format_room(entry.get('room', ''), subj_title, extra_note)

            teacher = entry['teacher']
            if 'Нурмухаметов' in teacher:
                teacher = f"{teacher} (Куратор)"

            note_extra = f" [{extra_note.title()}]" if extra_note else ""
            pairs.append({
                "id": f"sch-w{w}-{day_id}-{idx}",
                "pairNumber": entry['pair'],
                "timeStart": entry['timeStart'],
                "timeEnd": entry['timeEnd'],
                "subjectId": subj_id,
                "subjectName": subj_title,
                "type": entry['type'],
                "teacher": teacher,
                "room": room_str,
                "notes": f"Занятие по расписанию {entry.get('source', 'ИСУ УУНиТ')} ({entry['type']}){note_extra}"
            })

        days_data.append({
            "dayOfWeek": day_id,
            "dayName": day_name,
            "date": day_date.strftime("%Y-%m-%d"),
            "pairs": pairs
        })
    return days_data


def fetch_dev_schedule(group_id, semester_id):
    """Публичный календарь группы УУНиТ, без авторизации."""
    url = f"https://dev.uust-time.ru/api/v/852972/schedule/0/{group_id}/semester/{semester_id}?site=schedule"
    response = subprocess.run(
        [
            "curl", "--fail", "--silent", "--show-error", "--location",
            "--max-time", "15",
            "--header", "Origin: https://schedule.uust.ru",
            "--header", "Cache-Control: no-cache",
            url,
        ],
        check=True,
        capture_output=True,
    )
    data = json.loads(response.stdout)
    if not isinstance(data, list):
        raise ValueError("Некорректный ответ календаря УУНиТ")
    return data


def session_kind(value):
    kind = str(value).strip().lower().replace('ё', 'е')
    if kind == 'экзамен':
        return 'exam'
    if kind in ('консультация', 'консультация экзамена'):
        return 'consultation'
    if kind in ('зачет', 'диф. зачет', 'дифференцированный зачет', 'зачет с оценкой'):
        return 'credit'
    return None


def session_date(week, weekday):
    """Календарные даты по нумерации учебных недель УУНиТ."""
    week, weekday = int(week), int(weekday)
    if not 1 <= week <= 22 or not 1 <= weekday <= 7:
        raise ValueError("Недопустимая дата сессии")
    monday = SEMESTER_START - timedelta(days=SEMESTER_START.weekday())
    return (monday + timedelta(weeks=week - 1, days=weekday - 1)).date().isoformat()


def session_time(value):
    match = re.fullmatch(r'\s*(\d{2}:\d{2})\s*[-–—]\s*(\d{2}:\d{2})\s*', str(value or ''))
    if not match:
        return None, None
    start, end = match.groups()
    try:
        if datetime.strptime(start, '%H:%M') < datetime.strptime(end, '%H:%M'):
            return start, end
    except ValueError:
        pass
    return None, None


def make_session_event(subject, kind, date, room, time_start=None, time_end=None):
    if not subject or not kind:
        return None
    # Публикуем только групповые поля расписания — никаких идентификаторов студентов,
    # баллов, результатов экзамена, личных данных или содержимого личного кабинета.
    return {
        'subjectId': SUBJECT_MAP.get(subject),
        'subject': subject,
        'kind': kind,
        'date': date,
        'room': str(room).strip() if room else None,
        'timeStart': time_start,
        'timeEnd': time_end,
    }


def sort_session_events(events):
    unique = {json.dumps(e, sort_keys=True, ensure_ascii=False): e for e in events if e}
    return sorted(unique.values(), key=lambda e: (e['date'], e['timeStart'] or '', e['subject'], e['kind']))


def extract_dev_session(data):
    events = []
    for row in data:
        if not isinstance(row, dict) or str(row.get('student_group_number_id')) != str(GROUP_ID):
            continue
        kind = session_kind(row.get('type'))
        subject = str(row.get('schedule_subject_title') or '').strip()
        if not kind or not subject:
            continue
        time_start, time_end = session_time(row.get('schedule_time_title'))
        weeks = row.get('schedule_weeks')
        if not isinstance(weeks, list):
            continue
        for week in weeks:
            try:
                date = session_date(week, row.get('schedule_weekday_id'))
            except (TypeError, ValueError):
                continue
            events.append(make_session_event(subject, kind, date, row.get('room_title'), time_start, time_end))
    return sort_session_events(events)


def extract_isu_session(weeks):
    events = []
    for week, rows in weeks.items():
        for row in rows:
            kind = session_kind(row.get('type'))
            subject = str(row.get('subject') or '').strip()
            if not kind or not subject:
                continue
            try:
                date = session_date(week, row.get('day'))
            except (TypeError, ValueError):
                continue
            # ИСУ выдаёт номер пары, но не подтверждённое индивидуальное время сессии.
            # Не подставляем обычные звонки вместо времени экзамена.
            events.append(make_session_event(subject, kind, date, row.get('room')))
    return sort_session_events(events)


def session_keys(events):
    return {(e.get('subjectId'), e.get('kind')) for e in events if e.get('subjectId')}


def sync_session_calendar(root_dir, *, read_isu=False):
    """Обновляет отдельный снимок официальных групповых данных, не изменяя фото."""
    root_dir = Path(root_dir)
    target = root_dir / 'src' / 'data' / 'session-official.json'
    baseline = root_dir / 'src' / 'data' / 'session-calendar.json'
    try:
        manual = json.loads(baseline.read_text(encoding='utf-8'))
        expected = session_keys(manual['events'])
        if manual.get('group') != 'ПОНБ-УП-304С' or not expected:
            raise ValueError("Не найден эталонный календарь группы")
        previous = json.loads(target.read_text(encoding='utf-8')) if target.exists() else {}
    except (OSError, ValueError, KeyError) as e:
        print(f"Календарь сессии не обновлён: {e}")
        return False

    stamp = datetime.now(UFA_TZ).strftime('%Y-%m-%d %H:%M:%S UTC+5')
    snapshot = {
        'group': 'ПОНБ-УП-304С',
        'publicSchedule': previous.get('publicSchedule', {'lastSyncedAt': None, 'events': []}),
        'isuGroup': previous.get('isuGroup', {'lastSyncedAt': None, 'events': []}),
    }
    updated = False

    def save_source(key, events):
        nonlocal updated
        if not expected.issubset(session_keys(events)):
            print(f"Сессия: {key} вернул неполные данные, предыдущий снимок сохранён.")
            return
        snapshot[key] = {'lastSyncedAt': stamp, 'events': events}
        updated = True
        print(f"Сессия: {key}, {len(events)} групповых событий.")

    if read_isu:
        def read_week(week):
            return fetch_schedule_isu(create_opener(), week)
        try:
            with ThreadPoolExecutor(max_workers=5) as pool:
                weeks = dict(zip(range(18, 23), pool.map(read_week, range(18, 23))))
            isu_events = extract_isu_session(weeks)
            # If an out-of-range week is silently clamped by the endpoint, the
            # same examination may appear on several inferred dates. Reject that snapshot.
            if any(sum((e.get('subjectId'), e.get('kind')) == key for e in isu_events) != 1
                   for key in expected):
                print("Сессия: ИСУ не подтвердил однозначные события всех дат; снимок сохранён.")
            else:
                save_source('isuGroup', isu_events)
        except Exception as e:
            print(f"Сессия: групповой ИСУ недоступен ({type(e).__name__}), пробуем публичное расписание.")

    try:
        save_source('publicSchedule', extract_dev_session(fetch_dev_schedule(GROUP_ID, SEMESTER_ID)))
    except Exception as e:
        print(f"Сессия: публичное расписание недоступно ({type(e).__name__}), предыдущий снимок сохранён.")

    if updated:
        # Atomic replacement: keep the previous valid snapshot if interrupted.
        temp = target.with_suffix('.json.tmp')
        try:
            temp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temp.replace(target)
        except OSError as e:
            print(f"Сессия: снимок не сохранён ({type(e).__name__}).")
            return False
    return updated

def fetch_all_weeks_dev(group_id, semester_id):
    try:
        data = fetch_dev_schedule(group_id, semester_id)
        weeks_map = {w: [] for w in range(1, 18)}
        for e in data:
            if str(e.get('student_group_number_id')) != str(group_id):
                continue
            p_num = e['schedule_time_num']
            # Для группы Института права действуют свои звонки.
            t_start, t_end = PAIR_TIMES[p_num]
            bld = e.get('building_short_title', '')
            rm = e.get('room_title', '')
            entry = {
                'day': e.get('schedule_weekday_id'),
                'pair': p_num,
                'timeStart': t_start,
                'timeEnd': t_end,
                'subject': e.get('schedule_subject_title', ''),
                'type': e.get('type', 'Практика (семинар)'),
                'teacher': (e.get('teacher_fullname') or 'Преподаватель кафедры').strip(),
                'extraNote': e.get('comment') or '',
                'source': 'Расписание УУНиТ',
                'room': f"{bld} - {rm}".strip('- ') if rm else 'Институт права'
            }
            for w_str in e.get('schedule_weeks', []):
                if str(w_str).isdigit():
                    wn = int(w_str)
                    if 1 <= wn <= 17:
                        weeks_map[wn].append(entry)
        return weeks_map
    except subprocess.CalledProcessError as e:
        print("Ошибка API «Расписание УУНиТ»:", e.stderr.decode(errors="replace").strip())
        return {}
    except Exception as e:
        print("Ошибка API «Расписание УУНиТ»:", e)
        return {}

def move_criminal_law(entries):
    wednesday = {entry['pair']: entry for entry in entries if entry['day'] == 3}
    result = []
    for entry in entries:
        if (entry['day'] == 6 and entry['pair'] in (1, 2)
                and SUBJECT_MAP.get(entry['subject']) == 'ugolov-pravo-osob'):
            existing = wednesday.get(entry['pair'])
            if existing:
                if existing['subject'] == entry['subject']:
                    continue
                raise ValueError("Перенос уголовного права совпадает с другой парой в среду")
            entry = dict(entry, day=3, extraNote="Перенос с 19 декабря, аудиторию уточнить")
        result.append(entry)
    return result


def sync_all(target_week=None, force=False, schedule_only=False, *, isu_weeks=None, root_dir=None):
    if target_week is None:
        target_week = calculate_current_week()

    now_ufa = datetime.now(UFA_TZ)
    scope = "расписания" if schedule_only else "расписания и объявлений"
    print(f"[{now_ufa.strftime('%Y-%m-%d %H:%M:%S')} UTC+5] Синхронизация {scope} для недели {target_week}...")

    login, password = (None, None) if schedule_only else get_credentials()

    all_weeks_raw = isu_weeks or {}
    ann_entries = []

    if login and password:
        try:
            opener = create_opener()
            print(f"Авторизация в ИСУ УУНиТ под аккаунтом {login[:4]}***...")
            authenticate_isu(opener, login, password)

            # Параллельный сбор расписания всех 17 недель, объявлений и сессии
            with ThreadPoolExecutor(max_workers=6) as ex:
                f_ann = ex.submit(fetch_announcements_isu, opener)
                f_sess = ex.submit(fetch_session_data_isu, opener)
                week_futs = {w: ex.submit(fetch_schedule_isu, opener, w) for w in range(1, 18)}

                try:
                    ann_entries = f_ann.result(timeout=15)
                except Exception as e:
                    print("Предупреждение: не удалось получить объявления из ИСУ:", e)

                try:
                    f_sess.result(timeout=15)
                except Exception as e:
                    print("Предупреждение: не удалось получить сессию из ИСУ:", e)

                for w, fut in week_futs.items():
                    try:
                        all_weeks_raw[w] = fut.result(timeout=20)
                    except Exception as e:
                        print(f"Предупреждение: таймаут получения недели {w} из ИСУ: {e}")

            total_isu_pairs = sum(len(p) for p in all_weeks_raw.values())
            print(f"Из ИСУ УУНиТ получено: {total_isu_pairs} пар суммарно на 17 недель, {len(ann_entries)} объявлений.")
        except Exception as e:
            print("Ошибка при параллельном запросе к ИСУ УУНиТ:", e)

    # Публичный источник для расписания группы
    if not any(all_weeks_raw.values()):
        print(f"Запрос пар группы ПОНБ-УП-304С ({GROUP_ID}) через API «Расписание УУНиТ»...")
        all_weeks_raw = fetch_all_weeks_dev(GROUP_ID, SEMESTER_ID)

    if schedule_only and not any(all_weeks_raw.values()):
        print("API не вернул пары группы ПОНБ-УП-304С. Сохранено предыдущее расписание.", file=sys.stderr)
        return False

    # Чтение существующего расписания для сохранения стабильности данных
    root_dir = root_dir or Path(__file__).resolve().parent.parent
    sched_path = root_dir / 'src' / 'data' / 'schedule.json'
    ann_path = root_dir / 'src' / 'data' / 'announcements.json'

    existing_weeks = {}
    if sched_path.exists():
        try:
            with open(sched_path, 'r', encoding='utf-8') as f:
                old_json = json.load(f)
                if 'weeks' in old_json and isinstance(old_json['weeks'], dict):
                    existing_weeks = old_json['weeks']
        except Exception:
            pass

    # 1. Формирование расписания на весь семестр и на выбранную неделю
    monday_start = SEMESTER_START.replace(tzinfo=UFA_TZ) - timedelta(days=SEMESTER_START.weekday())
    weeks_dict = {}
    total_semester_pairs = 0

    for w in range(1, 18):
        week_monday = monday_start + timedelta(weeks=w - 1)
        week_sunday = week_monday + timedelta(days=6)
        entries = all_weeks_raw.get(w, [])
        # Перенос обеих пар уголовного права с 19 на 16 декабря 2026 г.
        if week_monday.date().isoformat() == "2026-12-14" and GROUP_ID == 13799:
            entries = move_criminal_law(entries)
        w_days = build_week_days(w, entries, monday_start)
        w_pairs_count = sum(len(d['pairs']) for d in w_days)

        # Если сеть вернула 0 пар, но в файле уже есть проверенные пары на эту неделю, не затираем их
        if w_pairs_count == 0 and str(w) in existing_weeks:
            old_w = existing_weeks[str(w)]
            if old_w.get('totalPairs', 0) > 0 and old_w.get('days'):
                w_days = old_w['days']
                w_pairs_count = old_w['totalPairs']

        total_semester_pairs += w_pairs_count

        weeks_dict[str(w)] = {
            "weekNumber": w,
            "weekType": "even" if w % 2 == 0 else "odd",
            "startDate": week_monday.strftime("%Y-%m-%d"),
            "endDate": week_sunday.strftime("%Y-%m-%d"),
            "label": f"{week_monday.strftime('%d.%m')} – {week_sunday.strftime('%d.%m')}",
            "totalPairs": w_pairs_count,
            "days": w_days
        }

    target_week_key = str(target_week)
    if target_week_key in weeks_dict:
        days_data = weeks_dict[target_week_key]["days"]
    else:
        days_data = weeks_dict.get("8", {}).get("days", [])

    # Сохранение расписания (с защитой от затирания при сбое авторизации или ночных работах ИСУ УУНиТ)
    if total_semester_pairs == 0:
        print("ВНИМАНИЕ: Из ИСУ УУНиТ получено 0 пар. Существующее расписание сохранено в безопасности (перезапись заблокирована).")
    else:
        saved_bell_sched = BELL_SCHEDULE
        if sched_path.exists():
            try:
                with open(sched_path, 'r', encoding='utf-8') as f:
                    old_data = json.load(f)
                    if 'bellSchedule' in old_data and old_data['bellSchedule']:
                        saved_bell_sched = old_data['bellSchedule']
            except Exception:
                pass

        doc_sched = {
            "group": "ПОНБ-УП-304С",
            "semester": "Осенний семестр 2026/2027",
            "timezone": "Asia/Yekaterinburg",
            "currentWeekNumber": target_week,
            "weekType": "even" if target_week % 2 == 0 else "odd",
            "building": "Институт права (ул. Достоевского, 131)",
            "lastSyncedAt": now_ufa.strftime('%Y-%m-%d %H:%M:%S UTC+5'),
            "totalSemesterPairs": total_semester_pairs,
            "totalSemesterWeeks": 17,
            "bellSchedule": saved_bell_sched,
            "weeks": weeks_dict,
            "days": days_data
        }
        with open(sched_path, 'w', encoding='utf-8') as f:
            json.dump(doc_sched, f, ensure_ascii=False, indent=2)
        print(f"Расписание ({total_semester_pairs} пар на 17 недель) сохранено в {sched_path}.")

        # Дополнительная репликация в public/data и android assets для прямого CDN и оффлайн-виджета
        public_sched = root_dir / 'public' / 'data' / 'schedule.json'
        public_sched.parent.mkdir(parents=True, exist_ok=True)
        with open(public_sched, 'w', encoding='utf-8') as f:
            json.dump(doc_sched, f, ensure_ascii=False, indent=2)

        android_sched = root_dir / 'android' / 'app' / 'src' / 'main' / 'assets' / 'schedule.json'
        android_sched.parent.mkdir(parents=True, exist_ok=True)
        with open(android_sched, 'w', encoding='utf-8') as f:
            json.dump(doc_sched, f, ensure_ascii=False, indent=2)

    if schedule_only:
        return True

    # 2. Формирование и слияние объявлений
    base_defaults = [
        {
            "id": "ann-1",
            "title": "Организационное собрание группы ПОНБ-УП-304С с куратором",
            "content": "Уважаемые студенты группы ПОНБ-УП-304С! В среду после 4 пары (в 14:40) в аудитории 107 (ул. Достоевского, 131) состоится кураторский час. Повестка: промежуточная аттестация, посещаемость занятий, подготовка к зачетной сессии и участие в научно-практической конференции Института права.",
            "date": "2026-10-21",
            "isPinned": True,
            "author": "Нурмухаметов Р.Н., куратор группы",
            "tag": "Куратор"
        },
        {
            "id": "ann-2",
            "title": "Расписание на осенний семестр 2026: актуальный график",
            "content": f"Утверждено и опубликовано расписание учебных занятий группы ПОНБ-УП-304С на {target_week}-ю неделю. Просьба обратить внимание на пары по административному процессу в четверг (ауд. 313) и финансовому праву (ауд. 405). Официальный первоисточник: https://law-bsu.ru/schedules.",
            "date": "2026-11-02",
            "isPinned": True,
            "author": "Учебная часть Института права",
            "tag": "Расписание"
        },
        {
            "id": "ann-3",
            "title": "Всероссийская студенческая научно-практическая конференция Института права УУНиТ",
            "content": "Кафедра уголовного права и процесса приглашает студентов специальности «Правовое обеспечение национальной безопасности» принять участие в секции уголовно-правовых и криминалистических исследований. Тезисы принимаются до 15 ноября.",
            "date": "2026-10-17",
            "isPinned": False,
            "author": "СНО Института права",
            "tag": "Наука"
        }
    ]

    curator_and_pinned = []
    if ann_path.exists():
        try:
            with open(ann_path, 'r', encoding='utf-8') as f:
                old_ann = json.load(f)
            for item in old_ann:
                if item.get('isPinned') or item.get('tag') in ('Куратор', 'Группа', 'Расписание', 'Наука') or not item.get('id', '').startswith('ann-isu-'):
                    curator_and_pinned.append(item)
        except Exception as e:
            print("Ошибка чтения существующих объявлений:", e)

    for b in base_defaults:
        if not any(x['id'] == b['id'] for x in curator_and_pinned):
            curator_and_pinned.append(b)

    # Исключаем дубликаты
    seen_ids = set()
    combined_ann = []

    for it in curator_and_pinned:
        if it['id'] not in seen_ids:
            seen_ids.add(it['id'])
            combined_ann.append(it)

    for it in ann_entries:
        if it['id'] not in seen_ids:
            seen_ids.add(it['id'])
            combined_ann.append(it)

    with open(ann_path, 'w', encoding='utf-8') as f:
        json.dump(combined_ann, f, ensure_ascii=False, indent=2)
    print(f"Объявления ({len(combined_ann)} шт.) успешно сохранены в {ann_path}.")

    public_ann = root_dir / 'public' / 'data' / 'announcements.json'
    public_ann.parent.mkdir(parents=True, exist_ok=True)
    with open(public_ann, 'w', encoding='utf-8') as f:
        json.dump(combined_ann, f, ensure_ascii=False, indent=2)

    return True

if __name__ == '__main__':
    if '--session-only' in sys.argv[1:]:
        root_dir = Path(__file__).resolve().parent.parent
        sys.exit(0 if sync_session_calendar(root_dir, read_isu='--session-isu' in sys.argv[1:]) else 1)
    target = None
    force = False
    for arg in sys.argv[1:]:
        if arg in ('--force', '-f'):
            force = True
        elif arg.isdigit():
            target = int(arg)
    if not sync_all(target, force=force, schedule_only='--schedule-only' in sys.argv[1:]):
        sys.exit(1)
