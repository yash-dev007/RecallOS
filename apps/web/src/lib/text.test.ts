import { describe, expect, it } from "vitest";
import { splitParagraphs } from "./text";

describe("splitParagraphs", () => {
  it("keeps blank-line paragraphs separate", () => {
    expect(splitParagraphs("First paragraph.\n\nSecond paragraph.")).toEqual([
      "First paragraph.",
      "Second paragraph.",
    ]);
  });

  it("rebuilds paragraphs from single-newline PDF lines", () => {
    const page = [
      "The Water Cycle",
      "Water on Earth is always moving. The Sun heats lakes, rivers and oceans, turning liquid water into",
      "vapour in a process called evaporation. As the vapour rises it cools and condenses into tiny droplets that form clouds.",
      "When droplets grow heavy enough, they fall as precipitation such as rain, snow or hail.",
    ].join("\n");
    expect(splitParagraphs(page)).toEqual([
      "The Water Cycle",
      "Water on Earth is always moving. The Sun heats lakes, rivers and oceans, turning liquid water into vapour in a process called evaporation. As the vapour rises it cools and condenses into tiny droplets that form clouds.",
      "When droplets grow heavy enough, they fall as precipitation such as rain, snow or hail.",
    ]);
  });

  it("joins a wrapped line that starts with a lowercase word", () => {
    expect(splitParagraphs("A short line that wraps\nonto the next line.")).toEqual([
      "A short line that wraps onto the next line.",
    ]);
  });

  it("handles Devanagari danda sentence endings", () => {
    const page = [
      "जल चक्र",
      "पानी पृथ्वी पर लगातार घूमता रहता है। सूरज की गर्मी से पानी वाष्प बनकर ऊपर उठता है।",
      "जब वाष्प ठंडी होती है तो वह बादल बनाती है।",
    ].join("\n");
    expect(splitParagraphs(page)).toEqual([
      "जल चक्र",
      "पानी पृथ्वी पर लगातार घूमता रहता है। सूरज की गर्मी से पानी वाष्प बनकर ऊपर उठता है।",
      "जब वाष्प ठंडी होती है तो वह बादल बनाती है।",
    ]);
  });

  it("keeps list items separate", () => {
    expect(splitParagraphs("Key terms:\n- evaporation\n- condensation")).toEqual([
      "Key terms:",
      "- evaporation",
      "- condensation",
    ]);
  });

  it("returns an empty list for blank text", () => {
    expect(splitParagraphs("   \n\n  ")).toEqual([]);
  });
});
