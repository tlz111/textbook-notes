import { spawn } from "node:child_process";
import {
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { homedir, tmpdir } from "node:os";
import { basename, dirname, extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PLUGIN_DIR = dirname(fileURLToPath(import.meta.url));
const CODEX_PLUGIN_DIR = join(PLUGIN_DIR, "codex-plugin");
const SKILL_DIR = join(CODEX_PLUGIN_DIR, "skills", "textbook-notes");
const SKILL_TEXT = readFileSync(join(PLUGIN_DIR, "skill", "textbook-notes.md"), "utf8");
const DOCX_SCRIPT = join(SKILL_DIR, "scripts", "textbook_docx.py");
const PDF_SCRIPT = join(SKILL_DIR, "scripts", "textbook_pdf.py");
const FIGURE_SCRIPT = join(SKILL_DIR, "scripts", "textbook_figure.py");

const MAX_RENDER_PAGES = 8;
const RENDER_DPI = 144;

let pythonPromise;

export const name = "textbook-notes";
export const inject = ["tools", "skills", "fs", "workingDirectory"];

function textBlocks(text) {
  return [{ type: "text", text }];
}

function clampText(text, limit = 4000) {
  const value = String(text ?? "").trim();
  return value.length > limit ? `${value.slice(0, limit)}\n…` : value;
}

function extensionOf(path) {
  return extname(path).toLowerCase();
}

function pythonCandidates() {
  const windows = process.platform === "win32";
  const executable = windows ? "python.exe" : join("bin", "python3");
  const candidates = [];
  const seen = new Set();
  const add = (value) => {
    if (typeof value !== "string" || value.trim().length === 0 || seen.has(value)) return;
    seen.add(value);
    candidates.push(value);
  };

  add(process.env.TEXTBOOK_NOTES_PYTHON);
  const primaryRuntime = process.env.DSH_PRIMARY_RUNTIME;
  if (primaryRuntime) add(join(primaryRuntime, "dependencies", "python", executable));
  const home = process.env.DSH_HOME || join(homedir(), ".dsh");
  const runtimeRoot = join(home, "dsh-runtimes");
  try {
    for (const entry of readdirSync(runtimeRoot)) {
      add(join(runtimeRoot, entry, "dependencies", "python", executable));
    }
  } catch {
    // No bundled runtime: fall back to the interpreter on PATH.
  }
  if (windows) {
    add("python");
    add("python3");
  } else {
    add("python3");
    add("python");
  }
  return candidates;
}

function runProcess(command, args, options = {}) {
  return new Promise((resolve, reject) => {
    if (options.signal?.aborted) {
      reject(new Error("operation aborted"));
      return;
    }
    const child = spawn(command, args, {
      cwd: options.cwd,
      env: options.env ?? process.env,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    let timedOut = false;
    let settled = false;
    const limit = options.maxBytes ?? 4_000_000;

    const finish = (callback) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", onAbort);
      callback();
    };
    const stop = () => {
      try {
        child.kill();
      } catch {
        // The process may already have ended.
      }
    };
    const onAbort = () => stop();
    const timer = setTimeout(() => {
      timedOut = true;
      stop();
    }, options.timeoutMs ?? 120_000);
    options.signal?.addEventListener("abort", onAbort, { once: true });

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString("utf8");
      if (stdout.length > limit) {
        stderr += "\nprocess output exceeded the bound";
        stop();
      }
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf8");
      if (stderr.length > limit) stderr = stderr.slice(-limit);
    });
    child.on("error", (error) => {
      finish(() => reject(error));
    });
    child.on("close", (code) => {
      finish(() => {
        if (timedOut) {
          reject(new Error("process timed out"));
          return;
        }
        if (code !== 0) {
          reject(new Error(clampText(stderr || stdout || `process exited with code ${code}`, 3000)));
          return;
        }
        resolve({ stdout, stderr });
      });
    });
  });
}

async function findPython() {
  if (pythonPromise !== undefined) return pythonPromise;
  pythonPromise = (async () => {
    for (const candidate of pythonCandidates()) {
      try {
        const result = await runProcess(
          candidate,
          ["-X", "utf8", "-c", "import docx, pypdf; print('ok')"],
          {
            env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
            timeoutMs: 20_000,
          },
        );
        if (result.stdout.trim() === "ok") return candidate;
      } catch {
        // Try the next interpreter.
      }
    }
    throw new Error(
      "No usable Python found. The bundled DSH Python is preferred; set TEXTBOOK_NOTES_PYTHON to an interpreter that has python-docx and pypdf.",
    );
  })();
  return pythonPromise;
}

async function runPython(script, args, exec, timeoutMs = 180_000) {
  const python = await findPython();
  const result = await runProcess(python, ["-X", "utf8", script, ...args], {
    signal: exec.signal,
    timeoutMs,
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  try {
    return JSON.parse(result.stdout.trim());
  } catch (error) {
    throw new Error(`converter returned invalid JSON: ${clampText(result.stdout, 1000)} (${error.message})`);
  }
}

async function resolveInput(ctx, exec, input, expected) {
  if (typeof input !== "string" || input.trim().length === 0) throw new Error("a non-empty path is required");
  const cwd = exec.agent === undefined ? process.cwd() : await ctx.workingDirectory.ensure(exec.agent, exec.signal);
  const target = await ctx.fs.resolve(input, { cwd, signal: exec.signal });
  const info = await ctx.fs.stat(target, exec.signal);
  if (info === undefined) throw new Error(`file not found: ${input}`);
  if (info.type !== "file") throw new Error(`not a regular file: ${input}`);
  const path = ctx.fs.processPath(target);
  if (expected && !expected.includes(extensionOf(path))) {
    throw new Error(`expected ${expected.join(" or ")} file, got: ${input}`);
  }
  return { path, target, info, cwd };
}

async function resolveOutput(ctx, exec, output, cwd, suffix) {
  if (typeof output !== "string" || output.trim().length === 0) throw new Error("a non-empty output path is required");
  let value = output.trim();
  if (extensionOf(value) === "") value += suffix;
  if (extensionOf(value) !== suffix) throw new Error(`output must end in ${suffix}`);
  const target = await ctx.fs.resolve(value, { cwd, signal: exec.signal });
  return ctx.fs.processPath(target);
}

function parsePositivePages(value) {
  if (!Array.isArray(value) || value.length === 0) throw new Error("pages must be a non-empty array");
  if (value.length > MAX_RENDER_PAGES) throw new Error(`pages accepts at most ${MAX_RENDER_PAGES} pages per call`);
  const pages = value.map((page) => Number(page));
  if (pages.some((page) => !Number.isSafeInteger(page) || page < 1)) {
    throw new Error("pages must contain one-based integers");
  }
  if (new Set(pages).size !== pages.length) throw new Error("pages must be distinct");
  return pages;
}

function pdfRenderContent(value) {
  const count = value.images.length;
  const blocks = [
    {
      type: "text",
      text: `Rendered ${count} page${count === 1 ? "" : "s"} of ${value.path} at ${value.dpi} DPI with ${value.renderer} (${value.pageCount} pages in the PDF).`,
    },
  ];
  for (const image of value.images) {
    blocks.push({
      type: "text",
      text: `Page ${image.page}: ${image.width}x${image.height} px`,
    });
    blocks.push({
      type: "image",
      attachment: {
        attachmentId: image.attachmentId,
        mediaType: image.mediaType,
        bytes: image.bytes,
        width: image.width,
        height: image.height,
      },
    });
  }
  return blocks;
}

function pdfContent(value) {
  const lines = [
    `PDF: ${value.pageCount} pages. Requested pages: ${value.pages.length}.`,
  ];
  if (value.outline.length > 0) {
    lines.push("", "Outline (title — PDF page):");
    for (const entry of value.outline) {
      lines.push(`${"  ".repeat(Math.max(0, entry.depth - 1))}${entry.title} — p.${entry.page}`);
    }
  }
  if (!value.hasText) {
    lines.push("", value.message);
  } else {
    lines.push("", value.message);
    for (const page of value.pages) {
      lines.push("", `--- PDF page ${page.page} (${page.chars} chars) ---`, page.text);
    }
    const emptyPages = value.pages
      .filter((page) => page.chars === 0)
      .map((page) => page.page);
    if (emptyPages.length > 0) {
      lines.push(
        "",
        `Pages with no extractable text: ${emptyPages.join(", ")}. Render those pages with textbook_pdf_render.`,
      );
    }
  }
  if (value.truncated) lines.push("", "Text output was truncated at the requested character limit.");
  return textBlocks(lines.join("\n"));
}

function fileContent(value) {
  const warnings = Array.isArray(value.warnings) && value.warnings.length > 0 ? `\nWarnings:\n- ${value.warnings.join("\n- ")}` : "";
  return textBlocks(
    `Wrote ${value.path} — ${value.title}\n(${value.bytes} bytes; ${value.headings} headings, ${value.equations} equations, ${value.tables} tables, ${value.images} images).${warnings}`,
  );
}

function figureContent(value) {
  const warnings = Array.isArray(value.warnings) && value.warnings.length > 0 ? `\nWarnings:\n- ${value.warnings.join("\n- ")}` : "";
  return textBlocks(`Created ${value.path} (${value.width}x${value.height} ${value.kind} figure).${warnings}`);
}

const PDF_OUTPUT_SCHEMA = {
  type: "object",
  additionalProperties: false,
  properties: {
    pageCount: { type: "integer" },
    outline: {
      type: "array",
      items: {
        type: "object",
        additionalProperties: false,
        properties: {
          title: { type: "string" },
          page: { type: "integer" },
          depth: { type: "integer" },
        },
        required: ["title", "page", "depth"],
      },
    },
    pages: {
      type: "array",
      items: {
        type: "object",
        additionalProperties: false,
        properties: {
          page: { type: "integer" },
          chars: { type: "integer" },
          text: { type: "string" },
        },
        required: ["page", "chars", "text"],
      },
    },
    hasText: { type: "boolean" },
    truncated: { type: "boolean" },
    message: { type: "string" },
  },
  required: ["pageCount", "outline", "pages", "hasText", "truncated", "message"],
};

const DOCX_OUTPUT_SCHEMA = {
  type: "object",
  additionalProperties: false,
  properties: {
    path: { type: "string" },
    bytes: { type: "integer" },
    title: { type: "string" },
    headings: { type: "integer" },
    equations: { type: "integer" },
    tables: { type: "integer" },
    images: { type: "integer" },
    warnings: { type: "array", items: { type: "string" } },
  },
  required: ["path", "bytes", "title", "headings", "equations", "tables", "images", "warnings"],
};

const FIGURE_OUTPUT_SCHEMA = {
  type: "object",
  additionalProperties: false,
  properties: {
    path: { type: "string" },
    width: { type: "integer" },
    height: { type: "integer" },
    kind: { type: "string" },
    warnings: { type: "array", items: { type: "string" } },
  },
  required: ["path", "width", "height", "kind", "warnings"],
};

const PDF_RENDER_OUTPUT_SCHEMA = {
  type: "object",
  additionalProperties: false,
  properties: {
    path: { type: "string" },
    pageCount: { type: "integer" },
    dpi: { type: "integer" },
    renderer: { type: "string" },
    images: {
      type: "array",
      items: {
        type: "object",
        additionalProperties: false,
        properties: {
          page: { type: "integer" },
          attachmentId: { type: "string" },
          mediaType: { type: "string" },
          bytes: { type: "integer" },
          width: { type: "integer" },
          height: { type: "integer" },
        },
        required: ["page", "attachmentId", "mediaType", "bytes", "width", "height"],
      },
    },
  },
  required: ["path", "pageCount", "dpi", "renderer", "images"],
};

export function apply(ctx) {
  ctx.effect(() => {
    const offSkill = ctx.skills.register({
      name: "textbook-notes",
      description:
        "Read a textbook section or scanned textbook PDF, explain each important derivation step, add labeled explanatory figures where the idea is geometric or structural, and build a Word study-notes document with native equations.",
      whenToUse:
        "Use when the user supplies a textbook, chapter, or section and asks for a summary, a derivation walkthrough, key-point extraction, or a Word study-notes document. Use once per requested section.",
      source: "runtime",
      invocation: { modelInvocable: true, userInvocable: true },
      content: SKILL_TEXT,
    });

    const offPdf = ctx.tools.register({
      name: "textbook_pdf",
      description:
        "Inspect a textbook PDF: page count, table-of-contents outline, and extracted text for a page range. Each page reports its char count, so you can detect scanned pages inside a mixed PDF; render any page whose char count is zero with textbook_pdf_render.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          path: { type: "string", description: "Path to the textbook PDF." },
          start_page: { type: "integer", description: "First one-based PDF page to extract; default 1." },
          end_page: { type: "integer", description: "Last PDF page to extract, inclusive; default start_page." },
          max_chars: {
            type: "integer",
            description: "Text budget across requested pages, from 1000 to 60000; default 16000.",
          },
          include_outline: { type: "boolean", description: "Include the PDF outline; default true." },
        },
        required: ["path"],
      },
      output: { schema: PDF_OUTPUT_SCHEMA, render: (_args, value) => pdfContent(value) },
      async execute(args, exec) {
        if (args.max_chars !== undefined && (!Number.isSafeInteger(args.max_chars) || args.max_chars < 1000 || args.max_chars > 60000)) {
          throw new Error("max_chars must be an integer from 1000 to 60000");
        }
        if (args.start_page !== undefined && (!Number.isSafeInteger(args.start_page) || args.start_page < 1)) {
          throw new Error("start_page must be a positive integer");
        }
        if (args.end_page !== undefined && (!Number.isSafeInteger(args.end_page) || args.end_page < 1)) {
          throw new Error("end_page must be a positive integer");
        }
        const start = args.start_page ?? 1;
        const end = args.end_page ?? start;
        if (end < start) throw new Error("end_page must be at least start_page");
        const input = await resolveInput(ctx, exec, args.path, [".pdf"]);
        return runPython(
          PDF_SCRIPT,
          [
            "--input",
            input.path,
            "--start",
            String(start),
            "--end",
            String(end),
            "--max-chars",
            String(args.max_chars ?? 16000),
            "--outline",
            args.include_outline === false ? "0" : "1",
          ],
          exec,
          60_000,
        );
      },
    });

    const offRender = ctx.tools.register({
      name: "textbook_pdf_render",
      description:
        "Render selected pages of a textbook PDF as images you can view. Use after textbook_pdf identifies the pages, or when textbook_pdf reports no extractable text because the book is scanned.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          path: { type: "string", description: "Path to the textbook PDF." },
          pages: {
            type: "array",
            items: { type: "integer" },
            description: `One-based PDF pages to render, at most ${MAX_RENDER_PAGES} distinct pages per call.`,
          },
          dpi: { type: "integer", description: "Render resolution from 72 to 200; default 144." },
        },
        required: ["path", "pages"],
      },
      output: { schema: PDF_RENDER_OUTPUT_SCHEMA, render: (_args, value) => pdfRenderContent(value) },
      async execute(args, exec) {
        if (exec.agent === undefined) throw new Error("textbook_pdf_render requires an Agent step");
        const pages = parsePositivePages(args.pages);
        const dpi = args.dpi ?? RENDER_DPI;
        if (!Number.isSafeInteger(dpi) || dpi < 72 || dpi > 200) throw new Error("dpi must be an integer from 72 to 200");
        const kit = ctx.get("officeKit");
        const attachments = ctx.get("attachments");
        if (kit === undefined) throw new Error("the Office rendering service is unavailable in this profile");
        if (attachments === undefined) throw new Error("the attachment service is unavailable in this profile");
        const input = await resolveInput(ctx, exec, args.path, [".pdf"]);
        const cwd = exec.agent === undefined ? process.cwd() : await ctx.workingDirectory.ensure(exec.agent, exec.signal);
        const displayPath = ctx.fs.processPath(input.target);
        const current = async () => {
          const info = await ctx.fs.stat(input.target, exec.signal);
          if (info === undefined || info.type !== "file" || info.version !== input.info.version) {
            throw new Error("the source PDF changed while rendering");
          }
        };
        await current();
        const source = {
          key: `textbook:${exec.agent.session.id}:${displayPath}`,
          version: input.info.version,
          ...(input.info.size === undefined ? {} : { bytes: input.info.size }),
          async read(signal, maxBytes) {
            await current();
            const bytes = await ctx.fs.readBytes(input.target, signal, maxBytes);
            await current();
            return { bytes, version: input.info.version };
          },
        };
        const limits = attachments.imageLimits;
        let result;
        try {
          result = await kit.renderImages(
            {
              extension: "pdf",
              source,
              pages,
              dpi,
              maxImages: Math.min(MAX_RENDER_PAGES, limits.maxImagesPerMessage),
              maxPixels: Math.min(8 * 1024 * 1024, limits.maxImagePixels),
              maxDimension: Math.min(8192, limits.maxImageDimension),
              maxBytes: Math.min(32 * 1024 * 1024, limits.maxMessageImageBytes),
            },
            exec.signal,
          );
        } catch (error) {
          throw new Error(`could not render pages from ${displayPath}: ${error?.message ?? error}`);
        }
        if (result.images.some((image) => image.png.byteLength > limits.maxImageBytes)) {
          throw new Error("rendered page exceeds the image size limit; request fewer pages or a lower DPI");
        }
        let refs;
        try {
          refs = await attachments.saveImages(
            result.images.map((image, index) => ({
              data: image.png,
              mediaType: "image/png",
              name: `${basename(displayPath)}-${result.images[index]?.page ?? index + 1}.png`,
            })),
          );
        } catch (error) {
          throw new Error(`could not store rendered page: ${error?.message ?? error}`);
        }
        return {
          path: displayPath,
          pageCount: result.pageCount,
          dpi: result.dpi,
          renderer: result.renderer,
          images: result.images.map((image, index) => {
            const ref = refs[index];
            return {
              ...(image.page === undefined ? {} : { page: image.page }),
              attachmentId: ref.attachmentId,
              mediaType: ref.mediaType,
              bytes: ref.bytes,
              width: ref.width,
              height: ref.height,
            };
          }),
        };
      },
    });

    const offFigure = ctx.tools.register({
      name: "textbook_figure",
      description:
        "Create a labeled explanatory diagram as a PNG for a study-notes document. Kinds: s_plane (poles/zeros, convergence regions), flow (block or decision diagrams), axes (waveforms and spectra), primitives (custom shapes). Use only when a figure genuinely explains the idea. Keep the canvas around 1200–1500 px wide so labels stay readable when inserted into Word.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          output: { type: "string", description: "Path for the generated .png, relative to the working directory or absolute." },
          kind: {
            type: "string",
            enum: ["s_plane", "flow", "axes", "primitives"],
            description: "Diagram family.",
          },
          spec: {
            type: "object",
            additionalProperties: true,
            description:
              "Diagram specification. s_plane uses panels with xlim, ylim, poles, zeros, rocs. flow uses nodes and edges. axes uses xlim, ylim, series. primitives uses elements. Include width and height in pixels.",
          },
        },
        required: ["output", "kind", "spec"],
      },
      output: { schema: FIGURE_OUTPUT_SCHEMA, render: (_args, value) => figureContent(value) },
      async execute(args, exec) {
        if (typeof args.spec !== "object" || args.spec === null || Array.isArray(args.spec)) {
          throw new Error("spec must be a JSON object");
        }
        const suffix = ".png";
        let output = args.output.trim();
        if (extensionOf(output) === "") output += suffix;
        if (extensionOf(output) !== suffix) throw new Error("output must end in .png");
        const cwd = exec.agent === undefined ? process.cwd() : await ctx.workingDirectory.ensure(exec.agent, exec.signal);
        const outputTarget = await ctx.fs.resolve(output, { cwd, signal: exec.signal });
        const outputPath = ctx.fs.processPath(outputTarget);
        const scratch = mkdtempSync(join(tmpdir(), "textbook-figure-"));
        const specPath = join(scratch, "spec.json");
        try {
          writeFileSync(specPath, JSON.stringify(args.spec), "utf8");
          return await runPython(
            FIGURE_SCRIPT,
            ["--kind", args.kind, "--spec", specPath, "--output", outputPath],
            exec,
            90_000,
          );
        } finally {
          try {
            rmSync(scratch, { recursive: true, force: true });
          } catch {
            // A leftover scratch directory is harmless.
          }
        }
      },
    });

    const offDocx = ctx.tools.register({
      name: "textbook_docx",
      description:
        "Convert Markdown study notes with LaTeX math and images into a formatted Word document. Supports headings, lists, tables, blockquotes, code blocks, images, and native Word equations. Use after writing the notes and generating any needed figures.",
      parameters: {
        type: "object",
        additionalProperties: false,
        properties: {
          input: { type: "string", description: "Path to the .md or .markdown study-notes file." },
          output: {
            type: "string",
            description: "Path for the .docx result. Relative paths use the working directory; omit to save beside the Markdown file.",
          },
          title: { type: "string", description: "Optional title overriding the Markdown front matter." },
          subtitle: { type: "string", description: "Optional subtitle overriding the Markdown front matter." },
        },
        required: ["input"],
      },
      output: { schema: DOCX_OUTPUT_SCHEMA, render: (_args, value) => fileContent(value) },
      async execute(args, exec) {
        const input = await resolveInput(ctx, exec, args.input, [".md", ".markdown", ".txt"]);
        const cwd = exec.agent === undefined ? process.cwd() : await ctx.workingDirectory.ensure(exec.agent, exec.signal);
        const output = args.output
          ? await resolveOutput(ctx, exec, args.output, cwd, ".docx")
          : await resolveOutput(ctx, exec, join(dirname(input.path), `${basename(input.path, extname(input.path))}.docx`), cwd, ".docx");
        if (input.path.toLowerCase() === output.toLowerCase()) throw new Error("input and output must differ");
        const pythonArgs = ["--input", input.path, "--output", output];
        if (args.title !== undefined) pythonArgs.push("--title", String(args.title));
        if (args.subtitle !== undefined) pythonArgs.push("--subtitle", String(args.subtitle));
        return runPython(DOCX_SCRIPT, pythonArgs, exec, 180_000);
      },
    });

    return () => {
      offDocx?.();
      offFigure?.();
      offRender?.();
      offPdf?.();
      offSkill?.();
    };
  });
}
