import { createContext, useContext, useState } from "react";
import { Icon } from "./icons";
import { Confirm, Switch } from "./ui";
import { Avatar } from "./Users";

/** The workspace on the page, and whether it has a look of its own there. */
export type LookPlace = {
    name: string;
    own: boolean;
    onOwn: (own: boolean) => void;
    /** This browser has a look of its own, which counts more. */
    device: boolean;
    onDevice: (on: boolean) => void;
} | null;

export const LookPlaceContext = createContext<LookPlace>(null);

/** Whose look is being changed, wherever something of a look can be changed. */
export function LookChip() {
    const place = useContext(LookPlaceContext);

    if (place?.device) {
        return (
            <span className="look-chip" title="What you change here counts only in this browser">
                <Icon name="panel" size={14} />
                Only this device
            </span>
        );
    }

    return place?.own ? (
        <span className="look-chip" title={`What you change here counts only in ${place.name}`}>
            <Avatar place name={place.name} size={16} />
            Only {place.name}
        </span>
    ) : null;
}

export function OwnLook() {
    const place = useContext(LookPlaceContext);
    const [asking, setAsking] = useState(false);

    if (!place) {
        return null;
    }

    return (
        <>
            <Switch
                label="Different appearance for this workspace"
                checked={place.own}
                disabled={place.device}
                onChange={(on) => (on ? place.onOwn(true) : setAsking(true))}
                hint={
                    place.device
                        ? "This device has an appearance of its own now, which counts in every workspace."
                        : place.own
                          ? `All appearance settings now count only in “${place.name}”. The other workspaces keep the shared look.`
                          : `“${place.name}” uses the shared look, so a change counts in every workspace without a look of its own. Turn this on to start from the look you have now and change only this workspace.`
                }
            />
            {asking && (
                <Confirm
                    onClose={() => setAsking(false)}
                    request={{
                        title: `Use the shared look in ${place.name}?`,
                        text: "The look of this workspace is deleted.",
                        action: "Use the shared look",
                        run: () => place.onOwn(false)
                    }}
                />
            )}
        </>
    );
}

/** A look for this browser alone, such as larger text on a phone. */
export function DeviceLook() {
    const place = useContext(LookPlaceContext);
    const [asking, setAsking] = useState(false);

    if (!place) {
        return null;
    }

    return (
        <>
            <Switch
                label="Different appearance on this device"
                checked={place.device}
                onChange={(on) => (on ? place.onDevice(true) : setAsking(true))}
                hint={
                    place.device
                        ? "All appearance settings now count only in this browser, in every workspace. Your own CSS and saved colours stay the same everywhere."
                        : "For a phone or another screen. Turn this on to start from the look you have now and change only this browser. It is kept in a cookie here."
                }
            />
            {asking && (
                <Confirm
                    onClose={() => setAsking(false)}
                    request={{
                        title: "Use the shared look on this device?",
                        text: "The look of this device is deleted.",
                        action: "Use the shared look",
                        run: () => place.onDevice(false)
                    }}
                />
            )}
        </>
    );
}
