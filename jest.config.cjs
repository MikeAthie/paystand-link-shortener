module.exports = {
  testEnvironment: "node",
  roots: ["<rootDir>/frontend/src", "<rootDir>/tests/unit/frontend"],
  testRegex: String.raw`[/\\]tests[/\\]unit[/\\]frontend[/\\].+\.test\.ts$`,
  restoreMocks: true,
  moduleNameMapper: {
    "\\.css$": "<rootDir>/tests/unit/frontend/empty-style.cjs",
  },
  transform: {
    "^.+\\.tsx?$": [
      "@swc/jest",
      {
        jsc: {
          parser: { syntax: "typescript", tsx: true },
          transform: { react: { runtime: "automatic" } },
        },
      },
    ],
  },
};
