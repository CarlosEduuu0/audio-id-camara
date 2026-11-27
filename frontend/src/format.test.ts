import { describe, expect, it } from "vitest";
import { eventLabel, formatClock, formatDate, formatHours, formatPlayback, formatSeconds } from "./format";

describe("format", () => {
  it("reads the clock time from an ISO timestamp without timezone shifts", () => {
    expect(formatClock("2025-06-10T20:08:40")).toBe("20:08:40");
    expect(formatClock("2025-06-10T20:08:40.500000+00:00")).toBe("20:08:40");
  });

  it("formats the date in Brazilian order", () => {
    expect(formatDate("2025-06-10T20:08:40")).toBe("10/06/2025");
  });

  it("formats seconds with a decimal comma", () => {
    expect(formatSeconds(7.94)).toBe("7,9 s");
    expect(formatSeconds(15)).toBe("15,0 s");
  });

  it("formats the query length as minutes and seconds", () => {
    expect(formatPlayback(21)).toBe("00:21,0");
    expect(formatPlayback(75.25)).toBe("01:15,3");
  });

  it("formats session durations as hours and minutes", () => {
    expect(formatHours(27000)).toBe("7h30");
    expect(formatHours(4620)).toBe("1h17");
  });

  it("drops the venue prefix from the event type", () => {
    expect(eventLabel("Plenário - Sessão Deliberativa")).toBe("Sessão Deliberativa");
    expect(eventLabel("Sessão Solene")).toBe("Sessão Solene");
  });
});
