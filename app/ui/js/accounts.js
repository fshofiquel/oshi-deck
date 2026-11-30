/* Your X sign-in (for Spaces and the Posts feed) and blocked channels (right-click > Block channel,
 * Settings > Channels to unblock). */
"use strict";


ACTIONS["x-login"] = () => { api().x_login(); toast("Sign in to X in the window that opened"); };
ACTIONS["x-logout"] = async () => { await api().x_logout(); };
onEvt("x-account", data => {
	S.xSignedIn = !!data;
	if (S.route.name === "settings") render(false);
	if (data) toast("Signed in to X - Spaces can play now");
});

// blocking channels (right-click a card > Block channel; Settings > Channels to unblock)
async function blockChannel(key, name) {
	S.settings.blocked_channels = await api().block_channel(key, name || "");
	if (S.draft) S.draft.blocked_channels = S.settings.blocked_channels;
	toast(`Blocked ${name || key} - unblock in Settings > Channels`);
	render(false);
}
ACTIONS["unblock-channel"] = async el => {
	S.settings.blocked_channels = await api().unblock_channel(el.dataset.key);
	if (S.draft) S.draft.blocked_channels = S.settings.blocked_channels;
	render(false);
};
