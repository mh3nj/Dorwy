import { FA_APP } from "./app";
import { FA_COMPONENTS_A } from "./components-a";
import { FA_COMPONENTS_B } from "./components-b";
import { FA_LIB } from "./lib";
import { FA_VIEWS_A } from "./views-a";
import { FA_VIEWS_B } from "./views-b";

/**
 * Every Farsi string lives here, split by area so no two people (or
 * agents) ever edit the same dictionary file. Keys are the exact
 * English source text, so a missing translation falls back to English
 * instead of showing a raw key.
 */
export const FA: Record<string, string> = {
  ...FA_LIB,
  ...FA_APP,
  ...FA_COMPONENTS_A,
  ...FA_COMPONENTS_B,
  ...FA_VIEWS_A,
  ...FA_VIEWS_B,
};
