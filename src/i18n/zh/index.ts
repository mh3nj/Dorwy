import { ZH_APP } from "./app";
import { ZH_COMPONENTS_A } from "./components-a";
import { ZH_COMPONENTS_B } from "./components-b";
import { ZH_LIB } from "./lib";
import { ZH_VIEWS_A } from "./views-a";
import { ZH_VIEWS_B } from "./views-b";

export const ZH: Record<string, string> = {
  ...ZH_LIB,
  ...ZH_APP,
  ...ZH_COMPONENTS_A,
  ...ZH_COMPONENTS_B,
  ...ZH_VIEWS_A,
  ...ZH_VIEWS_B,
};
