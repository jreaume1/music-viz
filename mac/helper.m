// What the panel needs Apple's own libraries for, on macOS (see README.md):
//   tap RATE [APP [FIFO]]   what plays (in that app alone, by its bundle id), as 16 bit stereo to stdout or a named pipe
//   play RATE VOLUME        plays 16 bit stereo from stdin (VOLUME: 65536 is 100%)
//   watch                   runs the AppleScripts of players.py, and tells when Spotify or Music do something
//   allowed                 whether macOS lets it record
#import <AppKit/AppKit.h>
#import <AudioToolbox/AudioToolbox.h>
#import <CoreAudio/CoreAudio.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <libproc.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#if __has_include(<CoreAudio/CATapDescription.h>)
#import <CoreAudio/AudioHardwareTapping.h>
#import <CoreAudio/CATapDescription.h>
#define TAPS 1
#endif

extern char **environ;

// --- the permission to record. There's no public call to ask for it: without these, macOS does once recording starts
static void *tcc(const char *name) {
    void *h = dlopen("/System/Library/PrivateFrameworks/TCC.framework/Versions/A/TCC", RTLD_NOW);
    return h ? dlsym(h, name) : NULL;
}

static int allowed(void) {      // 0: yes, 1: no, 2: not asked yet, -1: can't tell
    int (*f)(CFStringRef, CFDictionaryRef) = (int (*)(CFStringRef, CFDictionaryRef))tcc("TCCAccessPreflight");
    return f ? f(CFSTR("kTCCServiceAudioCapture"), NULL) : -1;
}

// macOS asks on behalf of the app a program was started from: the terminal, which can't ask for this. So this starts
// itself once more, on its own behalf (not a public call either; without it, the terminal has to be allowed by hand)
static void on_own_behalf(char **argv) {
    if (getenv("MUSICVIZ_OWN")) return;
    int (*disclaim)(posix_spawnattr_t *, int) = (int (*)(posix_spawnattr_t *, int))dlsym(RTLD_DEFAULT, "responsibility_spawnattrs_setdisclaim");
    char path[4096]; uint32_t size = sizeof path; posix_spawnattr_t a;
    if (!disclaim || _NSGetExecutablePath(path, &size) || posix_spawnattr_init(&a)) return;
    setenv("MUSICVIZ_OWN", "1", 1);
    if (!disclaim(&a, 1) && !posix_spawnattr_setflags(&a, POSIX_SPAWN_SETEXEC)) posix_spawn(NULL, path, NULL, &a, argv, environ);
}

// --- tap
static int out = STDOUT_FILENO;
static const char *fifo;                          // cava's: it starts reading it over now and then
static double to_rate, place, heard;              // place: between the last frame and the next, for the change of rate
static float before[2];

static void put(const void *data, size_t n) {
    const char *p = data;
    while (n && out >= 0) {
        ssize_t w = write(out, p, n);
        if (w > 0) { p += w; n -= (size_t)w; continue; }
        if (w < 0 && errno == EINTR) continue;
        if (!fifo) exit(0);                       // nobody listens any more
        close(out); out = -1;
    }
}

static int16_t sample(double v) { return (int16_t)(v > 1 ? 32767 : v < -1 ? -32767 : v * 32767); }

static void pass(const float *l, const float *r, UInt32 stride, UInt32 n, double step) {
    static int16_t buf[8192]; size_t k = 0;
    for (UInt32 i = 0; i < n; i++, l += stride, r += stride) {
        for (; place < 1; place += step) {
            buf[k++] = sample(before[0] + (*l - before[0]) * place); buf[k++] = sample(before[1] + (*r - before[1]) * place);
            if (k == 8192) { put(buf, sizeof buf); k = 0; }
        }
        place -= 1; before[0] = *l; before[1] = *r;
    }
    put(buf, k * sizeof *buf); heard = CFAbsoluteTimeGetCurrent();
}

#if TAPS
static AudioObjectID tap, device;
static AudioDeviceIOProcID proc;
static dispatch_queue_t line;
static NSArray<NSNumber *> *tapped;

static AudioObjectPropertyAddress about(AudioObjectPropertySelector what) {
    AudioObjectPropertyAddress a = {what, kAudioObjectPropertyScopeGlobal, kAudioObjectPropertyElementMain};
    return a;
}

static BOOL belongs(AudioObjectID o, NSString *app, NSString *path) {      // is it one of that app's processes?
    AudioObjectPropertyAddress a = about(kAudioProcessPropertyPID);
    pid_t pid = 0; UInt32 size = sizeof pid; char where[PROC_PIDPATHINFO_MAXSIZE] = "";
    if (AudioObjectGetPropertyData(o, &a, 0, NULL, &size, &pid)) return NO;
    proc_pidpath(pid, where, sizeof where);
    if (path && [[NSString stringWithUTF8String:where] hasPrefix:[path stringByAppendingString:@"/"]]) return YES;
    CFStringRef name = NULL; size = sizeof name; a = about(kAudioProcessPropertyBundleID);
    if (AudioObjectGetPropertyData(o, &a, 0, NULL, &size, &name) || !name) return NO;
    NSString *n = CFBridgingRelease(name);
    return [n isEqualToString:app] || [n hasPrefix:[app stringByAppendingString:@"."]]
        || ([app isEqualToString:@"com.apple.Safari"] && [n hasPrefix:@"com.apple.WebKit"]);
}

static NSArray<NSNumber *> *processes(NSString *app) {
    NSMutableArray<NSNumber *> *mine = [NSMutableArray array];
    AudioObjectPropertyAddress a = about(kAudioHardwarePropertyProcessObjectList); UInt32 size = 0;
    NSString *path = [NSWorkspace.sharedWorkspace URLForApplicationWithBundleIdentifier:app].path;
    if (AudioObjectGetPropertyDataSize(kAudioObjectSystemObject, &a, 0, NULL, &size) || !size) return mine;
    AudioObjectID *ids = malloc(size);
    if (ids && !AudioObjectGetPropertyData(kAudioObjectSystemObject, &a, 0, NULL, &size, ids))
        for (UInt32 i = 0; i < size / sizeof *ids; i++) if (belongs(ids[i], app, path)) [mine addObject:@(ids[i])];
    free(ids);
    return mine;
}

static void stop(void) {
    if (proc) { AudioDeviceStop(device, proc); AudioDeviceDestroyIOProcID(device, proc); proc = NULL; }
    if (device) { AudioHardwareDestroyAggregateDevice(device); device = 0; }
    if (tap) { AudioHardwareDestroyProcessTap(tap); tap = 0; }
}

static void start(NSString *app, BOOL anew) {
    NSArray<NSNumber *> *mine = app ? processes(app) : @[];
    if (!anew && [mine isEqualToArray:tapped]) return;
    // only gone ones: the tap goes on with the rest (making it again while the app's sound starts anew can silence it)
    if (!anew && mine.count && tap && [[NSSet setWithArray:mine] isSubsetOfSet:[NSSet setWithArray:tapped]]) return;
    stop(); tapped = mine;
    if (app && !mine.count) return;               // it makes no sound yet
    CATapDescription *d = app ? [[CATapDescription alloc] initStereoMixdownOfProcesses:mine]
                              : [[CATapDescription alloc] initStereoGlobalTapButExcludeProcesses:@[]];
    d.name = @"music-viz"; d.privateTap = YES; d.muteBehavior = CATapUnmuted;
    OSStatus bad = AudioHardwareCreateProcessTap(d, &tap);
    if (bad) { fprintf(stderr, "music-viz: no tap (%d)\n", (int)bad); tap = 0; return; }
    NSDictionary *what = @{@kAudioAggregateDeviceNameKey: @"music-viz", @kAudioAggregateDeviceUIDKey: NSUUID.UUID.UUIDString,
        @kAudioAggregateDeviceIsPrivateKey: @YES, @kAudioAggregateDeviceTapAutoStartKey: @YES,
        @kAudioAggregateDeviceTapListKey: @[@{@kAudioSubTapUIDKey: d.UUID.UUIDString, @kAudioSubTapDriftCompensationKey: @NO}]};
    bad = AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)what, &device);
    if (bad) { fprintf(stderr, "music-viz: no device for the tap (%d)\n", (int)bad); device = 0; stop(); return; }
    Float64 rate = 0; UInt32 size = sizeof rate; AudioObjectPropertyAddress a = about(kAudioDevicePropertyNominalSampleRate);
    if (AudioObjectGetPropertyData(device, &a, 0, NULL, &size, &rate) || rate < 8000) rate = 48000;
    double step = rate / to_rate;
    bad = AudioDeviceCreateIOProcIDWithBlock(&proc, device, line, ^(const AudioTimeStamp *now, const AudioBufferList *in,
            const AudioTimeStamp *when, AudioBufferList *o, const AudioTimeStamp *then) {
        if (!in || in->mNumberBuffers < 1) return;
        const AudioBuffer *b = in->mBuffers; UInt32 c = b->mNumberChannels;
        if (!b->mData || !c) return;
        const float *l = b->mData, *r = c > 1 ? l + 1 : in->mNumberBuffers > 1 && b[1].mData ? (const float *)b[1].mData : l;
        pass(l, r, c, b->mDataByteSize / (UInt32)sizeof(float) / c, step);
    });
    if (bad || (bad = AudioDeviceStart(device, proc))) { fprintf(stderr, "music-viz: the tap doesn't start (%d)\n", (int)bad); stop(); }
}

static int listen_in(NSString *app) {
    signal(SIGPIPE, SIG_IGN); line = dispatch_queue_create("music-viz.tap", DISPATCH_QUEUE_SERIAL);
    if (fifo) out = -1;
    dispatch_source_t t = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, line);
    dispatch_source_set_timer(t, DISPATCH_TIME_NOW, 50 * NSEC_PER_MSEC, 5 * NSEC_PER_MSEC);
    dispatch_source_set_event_handler(t, ^{       // opens the pipe once it's read, and is the silence while nothing plays
        if (fifo && out < 0 && (out = open(fifo, O_WRONLY | O_NONBLOCK)) >= 0) fcntl(out, F_SETFL, fcntl(out, F_GETFL) & ~O_NONBLOCK);
        static int16_t zeros[9600]; size_t n = (size_t)(to_rate / 20) * 2;
        if (CFAbsoluteTimeGetCurrent() - heard > 0.15) put(zeros, (n < 9600 ? n : 9600) * sizeof *zeros);
    });
    dispatch_resume(t);
    start(app, YES);
    void (*ask)(CFStringRef, CFDictionaryRef, void (^)(BOOL)) = (void (*)(CFStringRef, CFDictionaryRef, void (^)(BOOL)))tcc("TCCAccessRequest");
    if (ask && allowed() == 2) ask(CFSTR("kTCCServiceAudioCapture"), NULL, ^(BOOL ok) { if (ok) dispatch_async(dispatch_get_main_queue(), ^{ start(app, YES); }); });
    AudioObjectPropertyAddress a = about(kAudioHardwarePropertyDefaultOutputDevice);      // other headphones: another rate
    AudioObjectAddPropertyListenerBlock(kAudioObjectSystemObject, &a, dispatch_get_main_queue(), ^(UInt32 n, const AudioObjectPropertyAddress *p) { start(app, YES); });
    a = about(kAudioHardwarePropertyProcessObjectList);
    // the app's processes changed: taken in once they're settled. (A browser's seek starts its sound anew, and the
    // tap made again in the middle of that left Safari silent until the next seek)
    static unsigned settling;
    if (app) AudioObjectAddPropertyListenerBlock(kAudioObjectSystemObject, &a, dispatch_get_main_queue(), ^(UInt32 n, const AudioObjectPropertyAddress *p) {
        unsigned mine = ++settling;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 1500 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{ if (mine == settling) start(app, NO); });
    });
    [NSTimer scheduledTimerWithTimeInterval:1 repeats:YES block:^(NSTimer *timer) { if (getppid() == 1) exit(0); }];
    CFRunLoopRun();
    return 0;
}
#else
static int listen_in(NSString *app) { fprintf(stderr, "music-viz: recording needs macOS 14.2 or later\n"); return 1; }
#endif

// --- play
static volatile int ended;

static void more(void *unused, AudioQueueRef q, AudioQueueBufferRef b) {
    UInt32 got = 0;
    while (got < b->mAudioDataBytesCapacity) {
        ssize_t n = read(STDIN_FILENO, (char *)b->mAudioData + got, b->mAudioDataBytesCapacity - got);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        got += (UInt32)n;
    }
    if (!got) { ended = 1; return; }
    b->mAudioDataByteSize = got; AudioQueueEnqueueBuffer(q, b, 0, NULL);
}

static int play(double rate, double volume) {
    AudioStreamBasicDescription f = {.mSampleRate = rate, .mFormatID = kAudioFormatLinearPCM, .mBytesPerPacket = 4, .mFramesPerPacket = 1,
        .mFormatFlags = kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked, .mBytesPerFrame = 4, .mChannelsPerFrame = 2, .mBitsPerChannel = 16};
    AudioQueueRef q; OSStatus bad = AudioQueueNewOutput(&f, more, NULL, NULL, NULL, 0, &q);
    if (bad) { fprintf(stderr, "music-viz: can't play (%d)\n", (int)bad); return 1; }
    double v = volume / 65536; AudioQueueSetParameter(q, kAudioQueueParam_Volume, (float)(v * v * v));      // (as PulseAudio counts)
    for (int i = 0; i < 4 && !ended; i++) { AudioQueueBufferRef b; if (AudioQueueAllocateBuffer(q, 480 * 4, &b)) return 1; more(NULL, q, b); }
    AudioQueueStart(q, NULL);
    while (!ended) usleep(20000);
    usleep(80000); AudioQueueStop(q, true);       // (what's still queued)
    return 0;
}

// --- watch
static void say(NSString *s) { printf("%s\n", s.UTF8String); fflush(stdout); }

@interface Ear : NSObject
- (void)heard:(NSNotification *)n;
@end
@implementation Ear
- (void)heard:(NSNotification *)n { say([@"changed\t" stringByAppendingString:n.name]); }
@end

static void answer(NSString *asked, NSMutableDictionary<NSString *, NSAppleScript *> *known) {      // number, app and AppleScript (base64)
    NSArray<NSString *> *p = [asked componentsSeparatedByString:@"\t"];
    if (p.count < 3) return;
    if (![NSRunningApplication runningApplicationsWithBundleIdentifier:p[1]].count) { say([p[0] stringByAppendingString:@"\toff\t"]); return; }
    NSData *d = [[NSData alloc] initWithBase64EncodedString:p[2] options:0];
    NSString *source = d ? [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding] : nil;
    if (!source) return;
    NSAppleScript *s = known[source];
    if (!s) { if (known.count > 60) [known removeAllObjects]; s = [[NSAppleScript alloc] initWithSource:source]; known[source] = s; }
    NSDictionary *bad = nil; NSAppleEventDescriptor *r = [s executeAndReturnError:&bad];
    if (!r) { say([NSString stringWithFormat:@"%@\tno\t%@", p[0], bad[NSAppleScriptErrorNumber]]); return; }
    NSData *text = [(r.stringValue ?: @"") dataUsingEncoding:NSUTF8StringEncoding allowLossyConversion:YES];
    say([NSString stringWithFormat:@"%@\tok\t%@", p[0], [text base64EncodedStringWithOptions:0]]);
}

static int watch(void) {
    static Ear *ear; ear = [Ear new];
    for (NSString *name in @[@"com.spotify.client.PlaybackStateChanged", @"com.apple.Music.playerInfo"])
        [NSDistributedNotificationCenter.defaultCenter addObserver:ear selector:@selector(heard:) name:name object:nil
            suspensionBehavior:NSNotificationSuspensionBehaviorDeliverImmediately];
    NSMutableDictionary *known = [NSMutableDictionary dictionary];
    [NSThread detachNewThreadWithBlock:^{
        char *l = NULL; size_t room = 0; ssize_t n;
        while ((n = getline(&l, &room, stdin)) > 0) {
            NSString *s = [[NSString alloc] initWithBytes:l length:(NSUInteger)(l[n - 1] == '\n' ? n - 1 : n) encoding:NSUTF8StringEncoding];
            if (s) dispatch_async(dispatch_get_main_queue(), ^{ answer(s, known); });
        }
        exit(0);
    }];
    [NSTimer scheduledTimerWithTimeInterval:60 repeats:YES block:^(NSTimer *timer) {}];      // (keeps the loop going)
    CFRunLoopRun();
    return 0;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        const char *what = argc > 1 ? argv[1] : "";
        if (!strcmp(what, "tap") && argc > 2 && (to_rate = atof(argv[2])) >= 8000) {
            on_own_behalf(argv);
            if (argc > 4) fifo = argv[4];
            return listen_in(argc > 3 && *argv[3] ? [NSString stringWithUTF8String:argv[3]] : nil);
        }
        if (!strcmp(what, "play") && argc > 3) return play(atof(argv[2]), atof(argv[3]));
        if (!strcmp(what, "watch")) return watch();
        if (!strcmp(what, "allowed")) {
            on_own_behalf(argv); int n = allowed();
            puts(n == 0 ? "yes" : n == 1 ? "no" : n == 2 ? "not asked yet" : "unknown"); return 0;
        }
    }
    fputs("usage: music-viz-helper tap RATE [APP [FIFO]] | play RATE VOLUME | watch | allowed\n", stderr);
    return 2;
}
