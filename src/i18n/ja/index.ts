import { JA_APP } from "./app";
import { JA_COMPONENTS_A } from "./components-a";
import { JA_COMPONENTS_B } from "./components-b";
import { JA_LIB } from "./lib";
import { JA_VIEWS_A } from "./views-a";
import { JA_VIEWS_B } from "./views-b";

export const JA: Record<string, string> = {
  ...JA_LIB,
  ...JA_APP,
  ...JA_COMPONENTS_A,
  ...JA_COMPONENTS_B,
  ...JA_VIEWS_A,
  ...JA_VIEWS_B,
};
