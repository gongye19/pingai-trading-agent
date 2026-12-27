// A partial historical record may lack a date. Never translate an absent value.
export function trialStamp(date: string | undefined, when: (time: string) => string) {
  return date ? " · " + when(date) : "";
}
