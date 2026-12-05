#include "xf_event.h"
#include "xf_rail.h"

#include <freerdp/update.h>
#include <freerdp/window.h>
#include <stdio.h>
#include <winpr/synch.h>
#include <winpr/wlog.h>

static RAIL_WINDOW_MOVE_ORDER last_move;
static unsigned int moves;

static UINT record_move(RailClientContext* rail, const RAIL_WINDOW_MOVE_ORDER* order)
{
	(void)rail;
	last_move = *order;
	moves++;
	return CHANNEL_RC_OK;
}

static BOOL configure(xfContext* xfc, Window window, int x, int y, unsigned int width,
                      unsigned int height)
{
	XMoveResizeWindow(xfc->display, window, x, y, width, height);
	XSync(xfc->display, False);
	XEvent event = WINPR_C_ARRAY_INIT;
	return XCheckTypedWindowEvent(xfc->display, window, ConfigureNotify, &event) &&
	       xf_event_process(xfc->common.context.instance, &event);
}

int main(void)
{
	int result = 1;
	xfContext xfc = WINPR_C_ARRAY_INIT;
	freerdp instance = WINPR_C_ARRAY_INIT;
	rdpUpdate update = WINPR_C_ARRAY_INIT;
	rdpWindowUpdate window_update = WINPR_C_ARRAY_INIT;
	RailClientContext rail = WINPR_C_ARRAY_INIT;
	Window window = None;

	xfc.common.context.settings = freerdp_settings_new(0);
	xfc.display = XOpenDisplay(nullptr);
	xfc.mutex = CreateMutex(nullptr, FALSE, nullptr);
	if (!xfc.common.context.settings || !xfc.display || !xfc.mutex)
		goto done;

	instance.context = &xfc.common.context;
	xfc.common.context.instance = &instance;
	xfc.common.context.update = &update;
	update.window = &window_update;
	xfc.remote_app = TRUE;
	xfc.log = WLog_Get("com.freerdp.client.x11.test.nacre-remoteapp-move");
	xfc.screen = DefaultScreenOfDisplay(xfc.display);
	xfc.depth = DefaultDepthOfScreen(xfc.screen);
	xfc.drawable = RootWindowOfScreen(xfc.screen);
	rail.ClientWindowMove = record_move;
	if (!xf_rail_init(&xfc, &rail))
		goto done;

	window = XCreateSimpleWindow(xfc.display, xfc.drawable, 20, 30, 120, 100, 0, 0, 0);
	XSelectInput(xfc.display, window, StructureNotifyMask);
	XMapWindow(xfc.display, window);
	XSync(xfc.display, False);
	xfAppWindow app = WINPR_C_ARRAY_INIT;
	app.xfc = &xfc;
	app.windowId = 42;
	app.handle = window;
	app.x = app.windowOffsetX = 20;
	app.y = app.windowOffsetY = 30;
	app.width = app.windowWidth = 120;
	app.height = app.windowHeight = 100;
	app.is_mapped = TRUE;
	/* The test fixture owns its window and app record. */
	HashTable_ValueObject(xfc.railWindows)->fnObjectFree = nullptr;
	if (!HashTable_Insert(xfc.railWindows, &app.windowId, &app))
		goto done;

	if (!configure(&xfc, window, 75, 90, 120, 100) || moves != 1 || last_move.windowId != 42 ||
	    last_move.left != 75 || last_move.top != 90 || last_move.right != 195 ||
	    last_move.bottom != 190)
	{
		fprintf(stderr, "The unfocused move did not report its new RAIL bounds (%u reports).\n",
		        moves);
		goto free_pixmap;
	}
	if (!configure(&xfc, window, 75, 90, 130, 100) || moves != 1)
	{
		fprintf(stderr, "The unfocused resize was reported before focus returned.\n");
		goto free_pixmap;
	}
	xfc.focused = TRUE;
	if (!configure(&xfc, window, 75, 90, 140, 100) || moves != 2 || last_move.right != 215)
	{
		fprintf(stderr, "The focused resize did not report its new RAIL bounds.\n");
		goto free_pixmap;
	}
	result = 0;
free_pixmap:
	if (app.pixmap)
		XFreePixmap(xfc.display, app.pixmap);
done:
	xf_rail_uninit(&xfc, &rail);
	if (window != None)
		XDestroyWindow(xfc.display, window);
	if (xfc.display)
		XCloseDisplay(xfc.display);
	if (xfc.mutex)
		CloseHandle(xfc.mutex);
	freerdp_settings_free(xfc.common.context.settings);
	return result;
}
