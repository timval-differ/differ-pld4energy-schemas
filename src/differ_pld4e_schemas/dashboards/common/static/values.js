// @ts-check
/*
 * Reading form values: conditions, numbers, dates, times and timestamps, the
 * counterpart of common/values.py. No state: rules.js builds on them.
 */

export function lookup(key, local, root) {
  if (!key.startsWith('/')) return local[key];
  let value = root;
  for (const part of key.replace(/^\/+|\/+$/g, '').split('/')) {
    value = value && typeof value === 'object' ? value[part] : undefined;
  }
  return value;
}

export function evaluate(condition, local, root) {
  if (!condition) return true;
  if (condition.all) return condition.all.every((c) => evaluate(c, local, root));
  if (condition.any) return condition.any.some((c) => evaluate(c, local, root));
  const value = lookup(condition.key, local, root);
  if ('equals' in condition) {
    if (typeof condition.equals === 'boolean') return Boolean(value) === condition.equals;
    return value === condition.equals;
  }
  if ('in' in condition) return condition.in.includes(value);
  if ('has_type' in condition) {
    return (value || []).some((item) => item && condition.has_type.includes(item.type));
  }
  throw new Error('Unknown condition');
}

export function fieldOptions(field, local, root) {
  if (field.options_by) return field.options_by.map[lookup(field.options_by.key, local, root)] || [];
  return field.options || [];
}

export const NUMBER = /^[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$/;

// A comma that may group thousands ('12,000'), mirror values.THOUSANDS.
export const THOUSANDS = /^[-+]?[1-9][0-9]{0,2},[0-9]{3}([eE][-+]?[0-9]+)?$/;

/* A decimal comma made a '.', or null if the comma is ambiguous (mirror values.decimal_comma). */
export function decimalComma(text) {
  if (!text.includes(',')) return text;
  if (text.split(',').length > 2 || text.includes('.') || THOUSANDS.test(text)) return null;
  return text.replace(',', '.');
}

/* A number as typed in the form (mirror values.to_number and its NUMBER). */
export function toNumber(value) {
  if (typeof value === 'boolean' || value === null || value === undefined) return null;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value === 'string') {
    const text = decimalComma(value.trim());
    if (text === null || !NUMBER.test(text)) return null;
    const number = Number(text);
    return Number.isFinite(number) ? number : null;
  }
  return null;
}

/* A number but for its commas, e.g. '12,000' (mirror values.is_grouped_number). */
export function isGroupedNumber(value) {
  return typeof value === 'string' && value.includes(',') && NUMBER.test(value.trim().replaceAll(',', ''));
}

/* A real date as yyyy-mm-dd, not 2026-02-30 (mirror values.parse_date). */
export function isDate(value) {
  const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(typeof value === 'string' ? value : '');
  if (!match) return false;
  const [year, month, day] = match.slice(1).map(Number);
  const moment = new Date(Date.UTC(year, month - 1, day));
  return year >= 1 && moment.getUTCFullYear() === year
    && moment.getUTCMonth() === month - 1 && moment.getUTCDate() === day;
}

/*
 * A date and time as KSA 400 shows it, e.g. 'Mon Sep 21 11:59:09.213 2026':
 * a real date whose day of the week is right (mirror values.parse_timestamp).
 */
export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export const TIMESTAMP = new RegExp(`^(${WEEKDAYS.join('|')}) (${MONTHS.join('|')}) +([0-9]{1,2}) `
  + String.raw`([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,3}))? ([0-9]{4})$`);

export function isTimestamp(value) {
  const match = TIMESTAMP.exec(typeof value === 'string' ? value.trim() : '');
  if (!match) return false;
  const [weekday, month, day, hour, minute, second, , year] = match.slice(1);
  const moment = new Date(0);
  // Not Date.UTC: it takes years 0-99 as 1900-1999.
  moment.setUTCFullYear(Number(year), MONTHS.indexOf(month), Number(day));
  return Number(year) >= 1 && moment.getUTCFullYear() === Number(year)
    && moment.getUTCMonth() === MONTHS.indexOf(month) && moment.getUTCDate() === Number(day)
    && Number(hour) < 24 && Number(minute) < 60 && Number(second) < 60
    && WEEKDAYS[(moment.getUTCDay() + 6) % 7] === weekday;
}

/* hh:mm on a 24-hour clock (mirror values.parse_time). */
export function isTime(value) {
  return clockMinutes(value) !== null;
}

/*
 * A number as Python's f'{x:g}' writes it (sample._number_text): 6
 * significant digits, without trailing zeros, in exponent notation below
 * 1e-4 and from 1e6, e.g. 20, 12.5, 1.23457e+06, 5e-05.
 */
export function gText(x) {
  if (x === 0) return Object.is(x, -0) ? '-0' : '0';
  const [mantissa, exponentText] = x.toExponential(5).split('e');
  const exponent = Number(exponentText);
  const trim = (text) => (text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text);
  if (exponent < -4 || exponent >= 6) {
    return `${trim(mantissa)}e${exponent < 0 ? '-' : '+'}${String(Math.abs(exponent)).padStart(2, '0')}`;
  }
  return trim(x.toFixed(5 - exponent));
}

/* Nothing entered: also a text of only spaces (mirror values.is_empty). */
export function isEmpty(value) {
  if (typeof value === 'string') return !value.trim();
  return value === null || value === undefined || (Array.isArray(value) && !value.length);
}

export function clockMinutes(value) {
  return typeof value === 'string' && /^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(value)
    ? Number(value.slice(0, 2)) * 60 + Number(value.slice(3)) : null;
}

/*
 * [start, end] of each step in minutes from the run's day, null where not
 * given (mirror values.step_times): a time far (12 h) before the time before
 * it is on the next day, e.g. 00:10 after 23:30.
 */
export function stepMoments(data) {
  const run = data.run || {};
  const day = 24 * 60;
  let previous = isDate(run.date) ? clockMinutes(run.time) : null;
  return (data.steps || []).map((step) => ['start_time', 'end_time'].map((key) => {
    const clock = clockMinutes(step[key]);
    if (clock === null || previous === null) return null;
    let moment = Math.floor(previous / day) * day + clock;
    if (previous - moment > 12 * 60) moment += day;
    previous = moment;
    return moment;
  }));
}

/*
 * The run on the lab clock, as milliseconds (Date.UTC of the clock time, as
 * readers.readTsst reads a log): from its date and time to the latest end of
 * its steps, the end null if no step has one; null without a start. As the
 * schema crops the system logs (tsst.sections.TSSTLogs.run_end: the
 * dashboard sets no end time of the run).
 */
export function runWindow(data) {
  const run = data.run || {};
  const start = isDate(run.date) ? clockMinutes(run.time) : null;
  if (start === null) return null;
  const day = Date.parse(`${run.date}T00:00:00Z`);
  const ends = stepMoments(data).map(([, end]) => end).filter((end) => end !== null);
  return {start: day + start * 60000, end: ends.length ? day + Math.max(...ends) * 60000 : null};
}

/* 24-hour hh:mm from what was typed, e.g. 930, 9:30 or 9.30 → 09:30; else as typed. */
export function normalTime(value) {
  const match = /^(\d{1,2})[:.]?(\d{2})$/.exec((value || '').trim());
  if (!match) return value;
  const time = `${match[1].padStart(2, '0')}:${match[2]}`;
  return clockMinutes(time) === null ? value : time;
}
