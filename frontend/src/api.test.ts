import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, errorKind, queryAudio } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("errorKind", () => {
  it("maps API statuses to the screen states", () => {
    expect(errorKind(422)).toBe("unreadable");
    expect(errorKind(413)).toBe("too_large");
    expect(errorKind(503)).toBe("unavailable");
    expect(errorKind(0)).toBe("unavailable");
    expect(errorKind(500)).toBe("unknown");
  });
});

describe("queryAudio", () => {
  it("raises an ApiError with the server detail on failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "could not decode audio" }), { status: 422 })),
    );
    const error = await queryAudio(new File(["x"], "a.txt")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    expect((error as ApiError).detail).toBe("could not decode audio");
  });

  it("raises an unavailable ApiError when the server cannot be reached", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const error = await queryAudio(new File(["x"], "a.ogg")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(errorKind((error as ApiError).status)).toBe("unavailable");
  });
});
