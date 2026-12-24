import React from 'react';
import { Calendar, GraduationCap, Clock, MapPin, AlertTriangle } from 'lucide-react';
import manualData from '../data/session-calendar.json';
import officialData from '../data/session-official.json';
import sessionData from '../data/session.json';

type SessionKind = 'exam' | 'consultation' | 'credit';
type CalendarEvent = {
  subjectId: string | null;
  subject: string;
  kind: SessionKind;
  date: string;
  room: string | null;
  timeStart: string | null;
  timeEnd: string | null;
};
type SourceSnapshot = { lastSyncedAt: string | null; events: CalendarEvent[] };

const manual = manualData.events as CalendarEvent[];
const publicSource = officialData.publicSchedule as SourceSnapshot;
const isuSource = officialData.isuGroup as SourceSnapshot;
const kinds: Record<SessionKind, string> = {
  exam: 'Экзамен', consultation: 'Консультация', credit: 'Зачёт',
};
const dayFormat = new Intl.DateTimeFormat('ru-RU', {
  weekday: 'short', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
});
const dateLabel = (iso: string) => dayFormat.format(new Date(iso + 'T12:00:00Z'));
const norm = (value: string) => value.trim().toLocaleLowerCase('ru-RU').replace(/ё/g, 'е');
const sameSubject = (a: { subjectId: string | null; subject: string }, b: CalendarEvent) =>
  (a.subjectId !== null && a.subjectId === b.subjectId) || norm(a.subject) === norm(b.subject);
const sameEvent = (a: CalendarEvent, b: CalendarEvent) => a.kind === b.kind && sameSubject(a, b);
const time = (event: CalendarEvent) =>
  event.timeStart && event.timeEnd ? event.timeStart + '–' + event.timeEnd : 'время не указано';

function differs(primary: CalendarEvent, other: CalendarEvent) {
  return primary.date !== other.date ||
    (!!other.room && !!primary.room && primary.room !== other.room) ||
    (!!primary.timeStart && !!other.timeStart &&
      (primary.timeStart !== other.timeStart || primary.timeEnd !== other.timeEnd));
}

function SourceComparison({ event, data, name }: {
  event: CalendarEvent; data: SourceSnapshot; name: string;
}) {
  if (!data.lastSyncedAt) return null;
  const matches = data.events.filter(other => sameEvent(event, other));
  if (!matches.length) return (
    <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">{name}: событие не найдено</p>
  );
  return (
    <div className="mt-2 space-y-1">
      {matches.map((other, index) => {
        const conflict = differs(event, other);
        return (
          <div key={index} className={`text-xs p-2.5 rounded-lg border ${
            conflict ? 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200'
              : 'border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-300'
          }`}>
            <span className="font-semibold">{name}: </span>
            {dateLabel(other.date)} · {other.room ? 'ауд. ' + other.room : 'аудитория не указана'} · {time(other)}
            {conflict ? <p className="font-semibold mt-1">Есть расхождение — уточнить в ИСУ или деканате.</p>
              : !event.timeStart && other.timeStart ? <p className="mt-1">Дата и аудитория совпадают; время — только из этого источника, уточнить.</p>
              : <p className="mt-1">Известные сведения совпадают.</p>}
          </div>
        );
      })}
    </div>
  );
}

function DateCard({ event }: { event: CalendarEvent }) {
  return (
    <article className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-4 sm:p-5">
      <div className="flex items-start gap-3 justify-between">
        <div className="min-w-0">
          <div className="text-xs font-semibold uppercase tracking-wide text-brand-700 dark:text-brand-300">{kinds[event.kind]}</div>
          <h3 className="text-base font-bold mt-1 text-slate-900 dark:text-slate-100">{event.subject}</h3>
        </div>
        <span className="shrink-0 rounded-full bg-brand-50 text-brand-800 dark:bg-brand-950 dark:text-brand-200 px-2 py-1 text-[10px] font-semibold">По фото</span>
      </div>
      <p className="mt-3 flex items-center gap-2 font-semibold"><Calendar className="w-4 h-4 shrink-0" /> {dateLabel(event.date)}</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-sm text-slate-600 dark:text-slate-300">
        <span className="flex items-center gap-1"><MapPin className="w-4 h-4" /> {event.room ? 'Ауд. ' + event.room : 'Аудитория не указана'}</span>
        <span className="flex items-center gap-1"><Clock className="w-4 h-4" /> {time(event)}</span>
      </div>
      <SourceComparison event={event} data={publicSource} name="Расписание УУНиТ (API)" />
      <SourceComparison event={event} data={isuSource} name="Групповой календарь ИСУ" />
    </article>
  );
}

export const SessionPage: React.FC<{ onNavigatePrep: () => void }> = ({ onNavigatePrep }) => {
  const events = [...manual].sort((a,b) => a.date.localeCompare(b.date) || (a.timeStart || '').localeCompare(b.timeStart || ''));
  const credits = sessionData.currentSession.credits;
  const conflicts = events.filter(event =>
    [...publicSource.events, ...isuSource.events].some(other => sameEvent(event, other) && differs(event, other))
  ).length;
  const extra = [
    { name: 'Расписание УУНиТ (API)', data: publicSource },
    { name: 'Групповой календарь ИСУ', data: isuSource },
  ].flatMap(source => source.data.events
    .filter(event => !manual.some(m => sameEvent(m,event)) &&
      !(event.kind === 'credit' && credits.some(c => sameSubject(c,event))))
    .map(event => ({ event, name: source.name })));
  return (
    <div className="space-y-6 pb-12">
      <section className="rounded-2xl bg-gradient-to-br from-brand-950 to-brand-800 text-white p-5 sm:p-7 shadow-lg">
        <div className="flex items-center gap-2 text-amber-200 text-xs font-semibold uppercase tracking-wider"><GraduationCap className="w-5 h-5" /> 5 семестр · ПОНБ-УП-304С</div>
        <h1 className="mt-2 text-2xl sm:text-3xl font-bold">Зимняя сессия 2026/2027</h1>
        <p className="text-sm text-slate-200 mt-2">Расписание группы, экзамены, консультации и формы итогового контроля. Время Уфы (UTC+5).</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <span className="rounded-full bg-white/15 px-3 py-1 text-xs">{manual.filter(e => e.kind === 'exam').length} экзамена</span>
          <span className="rounded-full bg-white/15 px-3 py-1 text-xs">{manual.filter(e => e.kind === 'consultation').length} консультации</span>
          <span className="rounded-full bg-white/15 px-3 py-1 text-xs">{credits.length} зачётов по плану</span>
        </div>
        <button onClick={onNavigatePrep} className="mt-4 px-4 py-2 rounded-lg bg-amber-400 text-slate-950 text-sm font-bold hover:bg-amber-300">Перейти к билетам и карточкам</button>
      </section>

      <section className="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 p-4 text-sm text-amber-900 dark:text-amber-100">
        <div className="flex gap-2 items-start"><AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">Основное расписание — по фотографиям группы от 24.12.2026.</p>
            <p className="mt-1">Официальный API сверяется автоматически; {conflicts ? 'обнаружено расхождений: ' + conflicts + '. ' : ''}Даты с фото не заменяются автоматически. При расхождении уточняйте в ИСУ или у деканата. Время экзаменов на фото не указано.</p>
            <p className="mt-2 text-xs">Последний успешный запрос API: {publicSource.lastSyncedAt || 'нет данных'}.</p>
            <p className="text-xs">Групповой календарь ИСУ: {isuSource.lastSyncedAt || 'успешная синхронизация пока не подтверждена'}.</p>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="font-bold text-lg text-slate-900 dark:text-slate-100">Консультации</h2>
        <div className="grid gap-3 sm:grid-cols-2">{events.filter(e => e.kind === 'consultation').map(e => <DateCard key={e.subjectId + e.kind} event={e} />)}</div>
      </section>
      <section className="space-y-3">
        <h2 className="font-bold text-lg text-slate-900 dark:text-slate-100">Экзамены</h2>
        <div className="grid gap-3 sm:grid-cols-2">{events.filter(e => e.kind === 'exam').map(e => <DateCard key={e.subjectId + e.kind} event={e} />)}</div>
      </section>
      <section className="space-y-3">
        <h2 className="font-bold text-lg text-slate-900 dark:text-slate-100">Зачёты по учебному плану</h2>
        <p className="text-xs text-slate-500 dark:text-slate-400">Учебный план: снимок ИСУ от {sessionData.lastSyncedAt}. Даты зачётов не указаны на фотографиях, статус сдачи не публикуется.</p>
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 divide-y divide-slate-100 dark:divide-slate-800">
          {credits.map(c => {
            const found = [
              ...publicSource.events.filter(e => e.kind === 'credit' && sameSubject(c,e)).map(e => ({e,source:'Расписание УУНиТ (API)'})),
              ...isuSource.events.filter(e => e.kind === 'credit' && sameSubject(c,e)).map(e => ({e,source:'Групповой календарь ИСУ'}))
            ];
            return <div key={c.id} className="p-4 sm:px-5">
              <p className="font-semibold text-sm">{c.subject}</p>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">{c.controlType} · {found.length ? 'Дата из источника (уточнить)' : 'Дата и время не подтверждены'}</p>
              {found.map(({e,source},i) => <p key={i} className="text-xs mt-1">{source}: {dateLabel(e.date)} · {e.room ? 'ауд. ' + e.room : 'аудитория не указана'} · {time(e)}</p>)}
            </div>;
          })}
        </div>
      </section>
      {!!extra.length && <section className="space-y-3">
        <h2 className="font-bold text-lg">Дополнительные события из официальных источников</h2>
        <p className="text-xs text-slate-500 dark:text-slate-400">Не подтверждены фотографиями; сверяйте перед посещением.</p>
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 divide-y divide-slate-100 dark:divide-slate-800">
          {extra.map(({event,name},i) => <div key={i} className="p-4 text-sm"><p className="font-semibold">{kinds[event.kind]} · {event.subject}</p><p>{dateLabel(event.date)} · {event.room || 'аудитория не указана'} · {time(event)}</p><p className="text-xs text-slate-500">{name}</p></div>)}
        </div>
      </section>}
    </div>
  );
};
