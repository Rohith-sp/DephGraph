import { ApiError } from "@/lib/api";

/** Runs `build` and sends its text as a file; an API error keeps its status and message. */
export async function download(name: string, type: string, build: () => Promise<string>): Promise<Response> {
  try {
    return new Response(await build(), {
      headers: {
        "Content-Type": type,
        "Content-Disposition": `attachment; filename="${name.replace(/[^\w.-]+/g, "-")}"`,
        "Cache-Control": "no-store",
      },
    });
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    return new Response(e.message, { status: e.status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
}
