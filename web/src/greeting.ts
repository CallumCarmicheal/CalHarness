/** By the hour on this computer, from the first one to before the next group. */
const GREETINGS: [from: number, texts: string[]][] = [
    [0, ["Still up?", "Burning the midnight oil?", "Quiet hours", "The night is young"]],
    [5, ["Up early", "Good morning", "First light"]],
    [8, ["Good morning", "Morning", "A fresh start"]],
    [12, ["Good afternoon", "Afternoon", "Hello again"]],
    [17, ["Good evening", "Evening", "Winding down?"]],
    [22, ["Late one tonight?", "Good evening", "One more thing before bed?"]]
];

export const greetingsAt = (hour: number) => GREETINGS.findLast(([from]) => hour >= from)![1];

export const greeting = (now = new Date(), pick = Math.random()) => {
    const texts = greetingsAt(now.getHours());

    return texts[Math.floor(pick * texts.length)];
};
