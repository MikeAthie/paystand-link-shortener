module.exports = {
  testEnvironment: "node",
  testRegex: String.raw`[/\\]tests[/\\]unit[/\\]frontend[/\\].+\.test\.ts$`,
  restoreMocks: true,
  transform: {
    "^.+\\.ts$": ["@swc/jest", { jsc: { parser: { syntax: "typescript" } } }],
  },
};
