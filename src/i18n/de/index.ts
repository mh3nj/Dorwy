import { DE_APP } from "./app";
import { DE_COMPONENTS_A } from "./components-a";
import { DE_COMPONENTS_B } from "./components-b";
import { DE_LIB } from "./lib";
import { DE_VIEWS_A } from "./views-a";
import { DE_VIEWS_B } from "./views-b";

export const DE: Record<string, string> = {
  ...DE_LIB,
  ...DE_APP,
  ...DE_COMPONENTS_A,
  ...DE_COMPONENTS_B,
  ...DE_VIEWS_A,
  ...DE_VIEWS_B,
};
