/**
 * Content for the sign-in page's right-hand panel.
 *
 * NEEDS NATIVE REVIEW: the Nyanja, Bemba and Tonga lines below are drafts.
 * Native speakers can correct them here; nothing else needs to change.
 * This is an illustration only, labelled "Sample call" on the page. It is not real data.
 */

export interface SampleTurn {
  speaker: "agent" | "caller";
  /** BCP 47 language tag of the spoken line */
  lang: "ny" | "bem" | "toi" | "loz" | "en";
  text: string;
  english: string;
}

export const SAMPLE_CALL = {
  label: "Sample call",
  note: "Example only, not real data",
  needsNativeReview: true,
  turns: [
    { speaker: "agent", lang: "ny", text: "Muli bwanji, a Banda? Ndine Tumi.", english: "How are you, Mrs Banda? I'm Tumi." },
    { speaker: "caller", lang: "ny", text: "Nizalipira pa Lachisanu.", english: "I'll pay on Friday." },
    { speaker: "agent", lang: "ny", text: "Mwati muzalipira K150 pa Lachisanu. Ni zoona?", english: "You'll pay K150 on Friday. Is that right?" },
  ] as SampleTurn[],
  outcome: "Promise recorded",
};

export interface Greeting {
  text: string;
  lang: "ny" | "bem" | "toi" | "loz" | "en";
  language: string;
}

/** NEEDS NATIVE REVIEW */
export const GREETINGS: Greeting[] = [
  { text: "Muli bwanji", lang: "ny", language: "Nyanja" },
  { text: "Mwapoleni", lang: "bem", language: "Bemba" },
  { text: "Mwabuka buti", lang: "toi", language: "Tonga" },
  { text: "Hello", lang: "en", language: "English" },
];

/** Timings in milliseconds. */
export const SHOWCASE_TIMING = {
  firstTurnDelay: 700,
  betweenTurns: 1500,
  holdAtEnd: 3000,
  fadeOut: 600,
  greetingEvery: 3000,
  greetingFade: 400,
};
