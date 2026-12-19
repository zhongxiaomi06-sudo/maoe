export function solve(input) {
  return input.filter(value =>
    typeof value === "number" && Number.isInteger(value) && value > 0
  ).length;
}
