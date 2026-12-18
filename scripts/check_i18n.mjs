import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

/**
 * Static translation audit across all non-English dictionaries
 * (fa, de, ko, zh, ja, ar): collects every literal t("...") / tr("...")
 * key and verifies every dictionary covers 100% of literal keys as well
 * as full parity with the master dictionary key set.
 */
const root = path.resolve(
  path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")),
  "..",
);

const TARGET_LOCALES = ["fa", "de", "ko", "zh", "ja", "ar"];

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "node_modules" || entry.name === "dist") continue;
      walk(full, out);
    } else if (/\.(ts|tsx)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

function loadLocaleDict(locale) {
  const dict = new Map();
  const prefix = `${locale.toUpperCase()}_`;
  const localeDir = path.join(root, "src/i18n", locale);
  if (!fs.existsSync(localeDir)) return dict;

  for (const file of walk(localeDir)) {
    if (file.endsWith("index.ts")) continue;
    const source = ts.createSourceFile(
      file,
      fs.readFileSync(file, "utf8"),
      ts.ScriptTarget.Latest,
      true,
      ts.ScriptKind.TS,
    );
    const visit = (node) => {
      if (ts.isVariableDeclaration(node) && node.name.getText(source).startsWith(prefix) && node.initializer) {
        const obj = node.initializer;
        if (ts.isObjectLiteralExpression(obj)) {
          for (const prop of obj.properties) {
            if (!ts.isPropertyAssignment(prop)) continue;
            const name = prop.name;
            if (ts.isStringLiteral(name) || ts.isNoSubstitutionTemplateLiteral(name) || ts.isIdentifier(name)) {
              dict.set(name.text, prop.initializer.getText(source));
            }
          }
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(source);
  }
  return dict;
}

const used = new Map();
for (const file of walk(path.join(root, "src"))) {
  if (file.includes(`${path.sep}i18n${path.sep}`)) continue;
  const source = ts.createSourceFile(
    file,
    fs.readFileSync(file, "utf8"),
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX,
  );
  const visit = (node) => {
    if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && ["t", "tr"].includes(node.expression.text)) {
      const arg = node.arguments[0];
      if (arg && (ts.isStringLiteral(arg) || ts.isNoSubstitutionTemplateLiteral(arg))) {
        if (!used.has(arg.text)) used.set(arg.text, []);
        used.get(arg.text).push(path.relative(root, file));
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
}

const dicts = new Map();
for (const locale of TARGET_LOCALES) {
  dicts.set(locale, loadLocaleDict(locale));
}

const masterKeys = new Set([...(dicts.get("fa")?.keys() ?? [])]);
console.log(`literal keys used: ${used.size} | master dictionary keys: ${masterKeys.size}`);

let totalMissing = 0;
for (const locale of TARGET_LOCALES) {
  const dict = dicts.get(locale);
  const missingLiteral = [...used.keys()].filter((key) => !dict.has(key));
  const missingMaster = [...masterKeys].filter((key) => !dict.has(key));
  const missingSet = new Set([...missingLiteral, ...missingMaster]);
  totalMissing += missingSet.size;
  console.log(
    `[${locale}] keys=${dict.size} missing_literal=${missingLiteral.length} missing_parity=${missingMaster.length}`,
  );
  for (const key of [...missingSet].sort()) {
    const loc = used.get(key)?.[0] ?? "dynamic/master";
    console.log(`  MISSING [${locale}] ${JSON.stringify(key)}  <- ${loc}`);
  }
}

if (totalMissing > 0) {
  process.exitCode = 1;
}
