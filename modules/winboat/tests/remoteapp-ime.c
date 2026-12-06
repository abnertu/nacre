#include "xf_keyboard.h"

#include <X11/keysym.h>
#include <freerdp/input.h>
#include <freerdp/scancode.h>
#include <locale.h>
#include <stdio.h>

static const DWORD expected_keys[] = {
	RDP_SCANCODE_KEY_A, RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE,
	RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE, RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE,
};
static const UINT16 expected_text[] = { 0x4f60, 0x597d };
static size_t key_index;
static size_t text_index;
static BOOL valid = TRUE;

BOOL freerdp_input_send_keyboard_event_ex(rdpInput* input, BOOL down, BOOL repeat, DWORD code)
{
	(void)input;
	if (key_index / 2 >= ARRAYSIZE(expected_keys) || expected_keys[key_index / 2] != code ||
	    down != (key_index % 2 == 0) || (down && repeat))
	{
		fprintf(stderr, "Unexpected scan code 0x%x (down %d) at event %zu.\n", code, down,
		        key_index);
		valid = FALSE;
	}
	key_index++;
	return valid;
}

BOOL freerdp_input_send_unicode_keyboard_event(rdpInput* input, UINT16 flags, UINT16 code)
{
	(void)input;
	if (text_index / 2 >= ARRAYSIZE(expected_text) || expected_text[text_index / 2] != code ||
	    flags != (text_index % 2 == 0 ? 0 : KBD_FLAGS_RELEASE))
	{
		fprintf(stderr, "Unexpected Unicode unit 0x%x (flags 0x%x) at event %zu.\n", code,
		        flags, text_index);
		valid = FALSE;
	}
	text_index++;
	return valid;
}

int main(void)
{
	int result = 1;
	xfContext xfc = WINPR_C_ARRAY_INIT;
	rdpInput input = WINPR_C_ARRAY_INIT;
	xfc.common.context.input = &input;
	xfc.remote_app = TRUE;
	xfc.display = XOpenDisplay(nullptr);
	xfc.common.context.settings = freerdp_settings_new(0);
	if (!xfc.display || !xfc.common.context.settings || !setlocale(LC_ALL, ""))
		goto done;
	if (!freerdp_settings_set_bool(xfc.common.context.settings, FreeRDP_UnicodeInput, TRUE))
		goto done;

	const KeySym symbols[] = { XK_a, XK_BackSpace, XK_Delete };
	for (size_t index = 0; index < ARRAYSIZE(symbols); index++)
		xfc.X11_KEYCODE_TO_VIRTUAL_SCANCODE[XKeysymToKeycode(xfc.display, symbols[index])] =
		    expected_keys[index];
	xfc.modifierMap = XGetModifierMapping(xfc.display);
	if (!xfc.modifierMap)
		goto done;

	Window window = XCreateSimpleWindow(xfc.display, DefaultRootWindow(xfc.display),
	                                   10, 10, 500, 180, 0, 0, 0);
	XSelectInput(xfc.display, window, KeyPressMask | KeyReleaseMask);
	XMapWindow(xfc.display, window);
	XSetInputFocus(xfc.display, window, RevertToParent, CurrentTime);
	xf_keyboard_ime_focus(&xfc, window);
	if (!xfc.remoteImeContext)
	{
		fprintf(stderr, "Could not open the Chewing XIM context.\n");
		goto done;
	}

	puts("XIM ready");
	fflush(stdout);
	for (;;)
	{
		XEvent event = WINPR_C_ARRAY_INIT;
		XNextEvent(xfc.display, &event);
		const int handled = xf_keyboard_ime_event(&xfc, &event);
		if (handled < 0)
			break;
		if (handled || (event.type != KeyPress && event.type != KeyRelease))
			continue;
		const KeySym keysym = XLookupKeysym(&event.xkey, 0);
		if (event.type == KeyPress)
		{
			if (keysym == XK_Escape)
			{
				if (valid && key_index == ARRAYSIZE(expected_keys) * 2 &&
				    text_index == ARRAYSIZE(expected_text) * 2)
					result = 0;
				break;
			}
			xf_keyboard_key_press(&xfc, &event.xkey, keysym);
		}
		else
			xf_keyboard_key_release(&xfc, &event.xkey, keysym);
	}
	if (result)
		fprintf(stderr, "Unexpected RDP input (%zu scan code events, %zu Unicode events).\n",
		        key_index, text_index);
done:
	xf_keyboard_free(&xfc);
	freerdp_settings_free(xfc.common.context.settings);
	if (xfc.display)
		XCloseDisplay(xfc.display);
	return result;
}
