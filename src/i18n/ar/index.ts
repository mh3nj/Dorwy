import { AR_APP } from "./app";
import { AR_COMPONENTS_A } from "./components-a";
import { AR_COMPONENTS_B } from "./components-b";
import { AR_LIB } from "./lib";
import { AR_VIEWS_A } from "./views-a";
import { AR_VIEWS_B } from "./views-b";

export const AR: Record<string, string> = {
  ...AR_LIB,
  ...AR_APP,
  ...AR_COMPONENTS_A,
  ...AR_COMPONENTS_B,
  ...AR_VIEWS_A,
  ...AR_VIEWS_B,
};
