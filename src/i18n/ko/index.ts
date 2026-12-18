import { KO_APP } from "./app";
import { KO_COMPONENTS_A } from "./components-a";
import { KO_COMPONENTS_B } from "./components-b";
import { KO_LIB } from "./lib";
import { KO_VIEWS_A } from "./views-a";
import { KO_VIEWS_B } from "./views-b";

export const KO: Record<string, string> = {
  ...KO_LIB,
  ...KO_APP,
  ...KO_COMPONENTS_A,
  ...KO_COMPONENTS_B,
  ...KO_VIEWS_A,
  ...KO_VIEWS_B,
};
