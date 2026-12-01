import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const config = [
  {
    ignores: [
      ".next/**",
      "out/**",
      "node_modules/**",
      "playwright-report/**",
      "test-results/**",
      "next-env.d.ts",
      "src/api/schema.d.ts",
    ],
  },
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      "react/no-danger": "error",
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message:
            "Proibido dangerouslySetInnerHTML (WEB-TXT-001 / ADR-0018): renderize conteúdo apenas como texto.",
        },
        {
          selector: "Property[key.name='dangerouslySetInnerHTML']",
          message:
            "Proibido dangerouslySetInnerHTML (WEB-TXT-001 / ADR-0018): renderize conteúdo apenas como texto.",
        },
        {
          selector: "MemberExpression[property.name='innerHTML']",
          message:
            "Proibido innerHTML (WEB-TXT-001 / ADR-0018): renderize conteúdo apenas como texto.",
        },
      ],
    },
  },
];

export default config;
