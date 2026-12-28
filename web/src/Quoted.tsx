import { useState } from "react";
import { Icon } from "./icons";
import type { ContextPart } from "./types";

type About = NonNullable<ContextPart["about"]>;

const WAIT = 3000; // For a message far above, which is drawn only once it is near.

/** Goes to the card in an earlier message, or to the message if the card is not there any more. `far` brings a message into view that is not. */
export function goToCard({ message, title, card: name = title }: About, far: () => void): void {
    const until = performance.now() + WAIT;

    let asked = false;
    let frames = 0;

    const look = () => {
        const at = document.querySelector<HTMLElement>(`[data-message-id="${CSS.escape(message)}"]`);
        const drawn = at && at.dataset.away === undefined;
        const card = drawn ? at.querySelector<HTMLElement>(`[data-card="${CSS.escape(name)}"]`) : null;

        // The cards of a message that was just drawn follow a moment later.
        if (!card && performance.now() < until && (!drawn || (name && frames++ < 30))) {
            if (!asked && !drawn) {
                asked = true;
                far();
            }

            return void requestAnimationFrame(look);
        }

        const to = card ?? at;

        if (!to) {
            return;
        }

        to.scrollIntoView({ block: to.offsetHeight > innerHeight * 0.8 ? "start" : "center" });
        const colour = getComputedStyle(to).getPropertyValue("--accent");

        to.animate(
            [
                { outline: `2px solid ${colour}`, outlineOffset: "4px" },
                { outline: `2px solid ${colour}`, outlineOffset: "4px", offset: 0.7 },
                { outline: "2px solid transparent", outlineOffset: "4px" }
            ],
            2200
        );
    };

    look();
}

/** For messages from before cards were quoted: what went with the button leads to the reply above. */
export const olderQuote = (part: ContextPart, parent: string): About => ({
    message: parent,
    card: "",
    title: part.title ?? "From the reply above",
    text: part.text
        .replace(/^The block in question:\n/, "")
        .replace(/<\/?\w+>/g, " ")
        .trim()
        .slice(0, 300)
});

/** What a message is about: a card further up, with the start of its text and the last picture made from it. */
export function Quoted({ about, onGo }: { about: About; onGo: (about: About) => void }) {
    const [broken, setBroken] = useState(false);

    return (
        <button
            type="button"
            className="quoted"
            title="Go to the original"
            aria-label={`Go to the original: ${about.title}`}
            onClick={() => onGo(about)}
        >
            {about.image && !broken && <img src={about.image} alt="" loading="lazy" onError={() => setBroken(true)} />}
            <span className="quoted-words">
                <b>{about.title}</b>
                <span>{about.text}</span>
            </span>
            <Icon name="up" size={15} />
        </button>
    );
}
