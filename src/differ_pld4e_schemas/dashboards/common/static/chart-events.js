// @ts-check
import {pad} from './util.js';

/*
 * The events of a TSST log (what the operator did, e.g. a new setpoint), as
 * readers.readTsst reads them: [{x, clock, text}], `x` on the time axis of the
 * plots and `clock` on the lab clock (milliseconds, as values.runWindow). The
 * page's charts (charts.js) and the PDF (pdf.js, report.js) mark them as the
 * entry's figures do (tsst.sections.event_hover_text): a line across the plot
 * per event, its text shown on hover or listed, not written on the plot.
 */

/* The mark at the top of an event's line: half its width and its height, in px. */
export const EVENT_MARK = {half: 4, height: 6};
/* How close (px) the pointer has to be to an event for the tooltip to show it. */
const EVENT_REACH = 6;
/* The events a tooltip shows at most: events close together would fill the page. */
const EVENTS_IN_TOOLTIP = 3;

/*
 * The x range of a plot: that of its points, widened to its events. The points
 * are averaged over blocks of a long log, so an event in the first or last
 * block can lie just outside them.
 */
export function xRange({x, events = []}) {
  const xs = events.map((event) => event.x);
  return [Math.min(x[0], ...xs), Math.max(x[x.length - 1], ...xs)];
}

/*
 * The events within reach of the pointer at `px` (`sx`: an x to px), at most
 * EVENTS_IN_TOOLTIP of them, and how many more there are.
 */
export function eventsNear(events, px, sx) {
  const near = events.filter(({x}) => Math.abs(sx(x) - px) <= EVENT_REACH);
  return {shown: near.slice(0, EVENTS_IN_TOOLTIP), more: Math.max(0, near.length - EVENTS_IN_TOOLTIP)};
}

/* The time of an event on the lab clock, e.g. '09:14:30'. */
export function eventClock({clock}) {
  const time = new Date(clock);
  return [time.getUTCHours(), time.getUTCMinutes(), time.getUTCSeconds()].map(pad).join(':');
}

/*
 * The parts of an event's text (between its commas), at most `shown` of them
 * (the chart's `event_parts_shown`), then '…': an event can list every
 * setpoint of the gas system.
 */
export function eventParts({text}, shown) {
  const parts = text.split(',').map((part) => part.trim()).filter(Boolean);
  return parts.length > shown ? [...parts.slice(0, shown), '…'] : parts;
}
