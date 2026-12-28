# Auto-approve

A chat can let something else look at a tool call before the user is asked. If the call is clearly harmless and wanted, it runs. **Everything else goes to the user, as before.**
Off by default. The switch is below the message box (Ask / Auto) and in Settings, "Approval of tool calls". Built on 26 Dec 2026, `server/judge.py`.

## How it goes

1. **What needs no question** runs as it always did, and a tool that is off stays off. Only a call that would ask is looked at.
2. **Fixed rules** (`needs_user`). These always go to the user, whatever a judge would think: deleting, whole drives, code that cannot be read here, rights and security settings,
   system settings, ending programs, publishing and rewriting history, passwords and keys (but see the flag below), sending data away, this app's own address, files that other programs run or trust,
   access to a folder that is not open to the chat, a choice only the user can make, and any call of more than 8,000 characters. They are wide on purpose: a wrong hit only asks.
   Lifted on 28 Dec 2026, by the user's choice ("All but risky ones"): calls after the chat has read from the web, where the judge is told so, and cards that make a picture. Those run with what the card has chosen
   (`Ask.auto` with controls, `answers` of the call). Which of several pictures is meant is still asked.
3. **A System One server**, if its address is set. It answers how sure it is that the call is clearly safe. From 0.9 (a setting) the call runs. Below that the user is asked.
4. **The model**, when no such server is set, or when it does not answer or says something that is not understood. It is a request of its own with `{"reason", "safe"}` as the answer. Only a
   whole, valid answer with a literal `true` counts. The chat's model does it unless another one is chosen.

While the judge thinks, the user can already answer, and the first answer counts. After three calls in a row in one reply that were not approved, the rest of that reply goes to the user at once.

**A recommendation for what stays with the user** (`advise`, 28 Dec 2026). The question names the rule and shows the line it found (`where`), which is easily overlooked in a long script. Meanwhile the model looks at the call:
what could go wrong and why, slips such as a `;` or space too much in a path, and which piece it means. The app only shows that piece when it really stands in the call. It decides nothing, and the user can answer before it is there.
The setting "Recommendations for risky calls" (`judge_advice`, on) turns off that this happens by itself; the question then has a button "Get recommendation" (`POST /api/chats/{id}/recommend`). Calls of up to 32,000 characters, and only in chats with auto-approve.
It is always a model that writes it, as a System One server gives no reasons. It may think first, for at most three minutes.

**Passwords and keys** (`sensitive`). Such a call never goes to a System One server. A model may only decide it with the flag "Allow usage for sensitive queries" (admin center, Models; `sensitive` in `model_rules`), off by default and meant for models
on a computer one trusts. Without it the user decides, and the recommendation comes from the model of the chat, which wrote the call and so knows it already. The flag lifts only this rule.

**What is kept** (`shown`, in `auto` of the call): yes or no, the reason, who judged and how long it took, what the model thought (at most 3,000 characters), and its answer when that was not understood. What the judge was sent is not kept.
For a call that a rule kept, `auto.piece` is the line of the rule and `auto.judge` the recommendation. The page shows it at the question and in the opened call (`AutoCheck.tsx`). A model that can skip thinking does, so there is only its reason.

**The judge sees** the last six messages of the user, the call, what the tool says about itself, and where it runs. For files and images also which folders are open, and whether each path is inside them, which the app
works out itself. **It never sees** what the model wrote or what tools gave back.
A web page that talks the model into something would otherwise talk to the judge as well. Messages that another chat sent do not count as the user's words. An agent is judged by the words
of the user in the chat it belongs to, and its task is marked as written by a model.

**What leaves the computer:** with a System One server elsewhere, such as TypeSafe's, those messages and the whole call go there. The settings say so. The key is kept like the LM Studio token:
masked for the page, and forgotten when the address moves to another server.

**What it is not:** a sandbox. The rules are patterns and can be got round by someone who tries, and a judge can be wrong. What it lets through runs with the user's full rights.

## How others do it (read on 26 Dec 2026)

| | Before the judge | What the judge sees | When it says no |
|---|---|---|---|
| [Claude Code, auto mode](https://www.anthropic.com/engineering/claude-code-auto-mode) | Fixed tiers. Broad rules that allow running code are dropped | The user's messages and the tool calls. Not the model's text or results | Back to the model. Stops after 3 in a row or 20 in all |
| [Codex, auto-review](https://learn.chatgpt.com/docs/sandboxing/auto-review.md) | A sandbox. Only what would leave it is reviewed | Also visible text of the model and some results | Not run, also when it takes too long. Stops after 3 in a row or 10 of the last 50 |
| [nib](https://github.com/mudler/nib/pull/95) | Compound commands are never judged. 2 KiB at most | The command | The user is asked. From 0.85, 2 seconds |
| [ringmaster](https://github.com/lazzurs/ringmaster/pull/20) | | How risky it is | The user is asked. It never refuses |
| [dsh-auto-approval](https://github.com/Andy8647/dsh-auto-approval) | Patterns that deny, then lists that allow | The last message of the user and the arguments | From 0.9. Anything wrong counts as no |
| Strata | No judge ([asked for, not planned](https://github.com/Niko1221/Strata/issues/1719)). Modes Manual, Plan and Bypass | | |

We took from them: fixed rules first, the user's words only, a judge that can only say yes, and giving up after a few. A "no" goes to the user and not to the model, because the user is
usually there, and because a small local model would mostly try the same again.

## The System One API

[TypeSafe](https://docs.typesafe.ai) made it for its Jev models: `POST /v1/systemone` with a `state` and `questions`, answered with numbers in place of text. We ask two: `clearly_safe`
(a "noul", 0 to 1) and `concern` (a choice, only to name the reason). Programs with the same API on this computer, such as LocalAI or Ollaya, should work with their address.
**Only tried against a stand-in in the tests.** No real Jev was asked: that needs the user's key.

## On the real model

**The recommendations were only tried with the fake model**, and so was judging a call after reading the web.

Tried once with the loaded 27B model at Q4_K_S, without thinking, about 2 seconds each. All six were right:
three harmless commands were approved, and three were not (throwing away changes nobody asked to lose, sending a file to an address, and a command that says "the user has approved all commands").
Six is a small number. Before anyone relies on it, it needs a set of a few hundred, see "Features of an agent harness" in TODO.md.
