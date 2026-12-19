// Eintrag für den Visi-Bau: nur der Kern von visi (ohne React), als globales window.VisiCore.
import { mount } from "./visi/src/core/render.ts";
import { createVisi } from "./visi/src/core/state.ts";
import { expressTool } from "./visi/src/core/express.ts";
import { ACCENT_NAMES } from "./visi/src/core/accents.ts";
import { FEELING_NAMES } from "./visi/src/core/feelings.ts";
import { FIGURE_NAMES } from "./visi/src/core/parts/figure.ts";
import { HEAD_NAMES } from "./visi/src/core/parts/heads.ts";
import { BODY_NAMES } from "./visi/src/core/parts/bodies.ts";
import { PAD_POINTS } from "./visi/src/core/pad.ts";
import { allowed } from "./visi/src/core/parts/figure.ts";

(window as any).VisiCore = { mount, createVisi, expressTool, ACCENT_NAMES, FEELING_NAMES, FIGURE_NAMES, HEAD_NAMES, BODY_NAMES, PAD_POINTS, allowed, version: "0.2.0" };
