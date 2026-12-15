#import <Cocoa/Cocoa.h>
#include <vlc/vlc.h>
#include <unistd.h>
#include <stdatomic.h>

enum { FrameWidth = 320, FrameHeight = 180, FramePitch = FrameWidth * 4 };

@interface FrameSink : NSObject {
@public
    atomic_bool active;
    atomic_uint frames;
    unsigned char pixels[FramePitch * FrameHeight];
}
@property (weak) NSView *view;
@end
@implementation FrameSink
@end

static void *LockFrame(void *opaque, void **planes) {
    FrameSink *sink = (__bridge FrameSink *)opaque;
    planes[0] = sink->pixels;
    return opaque;
}

static void DisplayFrame(void *opaque, void *picture) {
    FrameSink *sink = (__bridge FrameSink *)opaque;
    if (!atomic_load(&sink->active)) return;
    NSData *data = [[NSData alloc] initWithBytes:sink->pixels length:sizeof(sink->pixels)];
    dispatch_async(dispatch_get_main_queue(), ^{
        if (!atomic_load(&sink->active) || !sink.view) return;
        CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)data);
        CGColorSpaceRef colorSpace = CGColorSpaceCreateDeviceRGB();
        CGImageRef image = CGImageCreate(FrameWidth, FrameHeight, 8, 32, FramePitch, colorSpace,
            kCGBitmapByteOrder32Little | kCGImageAlphaNoneSkipFirst, provider, NULL, false, kCGRenderingIntentDefault);
        if (image) {
            sink.view.layer.contents = (__bridge id)image;
            atomic_fetch_add(&sink->frames, 1);
            CGImageRelease(image);
        }
        CGColorSpaceRelease(colorSpace);
        CGDataProviderRelease(provider);
    });
}

static NSString *Workspace(void) {
    return [NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent stringByDeletingLastPathComponent];
}

static NSString *At(NSString *relative) {
    return [Workspace() stringByAppendingPathComponent:relative];
}

static id ReadJSON(NSString *relative) {
    NSData *data = [NSData dataWithContentsOfFile:At(relative)];
    return data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL] : nil;
}

static NSTask *Guide(NSArray<NSString *> *args) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/usr/bin/python3"];
    task.arguments = [@[@"-B", At(@"work/guide.py")] arrayByAddingObjectsFromArray:args];
    return task;
}

static libvlc_instance_t *NewEngine(void) {
    setenv("VLC_PLUGIN_PATH", At(@"work/player/VLC.app/Contents/MacOS/plugins").fileSystemRepresentation, 1);
    const char *args[] = {"--ignore-config", "--no-video-title-show", "--no-plugins-cache",
                         "--aout=auhal", "--avcodec-hw=none"};
    return libvlc_new(sizeof(args) / sizeof(args[0]), args);
}

static libvlc_media_player_t *NewPlayer(libvlc_instance_t *engine, int fd, NSInteger service, FrameSink *sink) {
    libvlc_media_t *media = libvlc_media_new_fd(engine, fd);
    if (!media) return NULL;
    if (service > 0) {
        NSString *option = [NSString stringWithFormat:@":program=%ld", (long)service];
        libvlc_media_add_option(media, option.UTF8String);
    }
    libvlc_media_player_t *player = libvlc_media_player_new_from_media(media);
    libvlc_media_release(media);
    if (player) {
        libvlc_video_set_callbacks(player, LockFrame, NULL, DisplayFrame, (__bridge void *)sink);
        libvlc_video_set_format(player, "RV32", FrameWidth, FrameHeight, FramePitch);
    }
    return player;
}

// 接続している DT-H33/U2 の USB シリアル番号を ioreg から読む
static NSString *TunerSerial(void) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/usr/sbin/ioreg"];
    task.arguments = @[@"-r", @"-n", @"DT-H33/U2", @"-d", @"1", @"-w0"];
    NSPipe *pipe = [NSPipe pipe];
    task.standardOutput = pipe;
    task.standardError = NSFileHandle.fileHandleWithNullDevice;
    if (![task launchAndReturnError:NULL]) return @"";
    NSData *data = [pipe.fileHandleForReading readDataToEndOfFile];
    [task waitUntilExit];
    NSString *text = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] ?: @"";
    NSRegularExpression *re = [NSRegularExpression regularExpressionWithPattern:@"\"kUSBSerialNumberString\" = \"([^\"]+)\"" options:0 error:NULL];
    NSTextCheckingResult *m = [re firstMatchInString:text options:0 range:NSMakeRange(0, text.length)];
    return m ? [text substringWithRange:[m rangeAtIndex:1]] : @"";
}

static NSTask *Tune(NSInteger channel, NSPipe *pipe, id errors) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:At(@"work/dth-2.0.0-aarch64-apple-darwin/dth")];
    task.arguments = @[@"tune", @"--serial", TunerSerial(), @"--mode", @"device",
                       @"--channel", @(channel).stringValue,
                       @"--app-keys", At(@"work/pcast-dll/app/Cobalt/CoBDACom.dll"), @"--no-state",
                       @"--log-level", @"info"];
    task.standardOutput = pipe;
    task.standardError = errors;
    return task;
}

@interface Viewer : NSObject <NSApplicationDelegate, NSWindowDelegate>
@property NSWindow *window;
@property NSView *video;
@property FrameSink *frameSink;
@property NSPopUpButton *stations;
@property NSButton *scanButton;
@property NSTextField *programme;
@property NSArray<NSDictionary *> *channels;
@property NSDictionary *activeStation;
@property NSTextField *status;
@property NSButton *toggle;
@property NSTask *task;
@property NSTask *relay;
@property NSTask *scanTask;
@property NSPipe *pipe;
@property NSTimer *timer;
@property NSTimer *scanTimer;
@property NSFileHandle *log;
@property libvlc_instance_t *engine;
@property libvlc_media_player_t *player;
@property BOOL stopping;
@property BOOL quitting;
@property BOOL smoke;
@property BOOL displayedVideo;
@property BOOL pendingTune;
@end

@implementation Viewer
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    self.engine = NewEngine();
    NSMenu *menuBar = [NSMenu new];
    NSMenuItem *appItem = [NSMenuItem new];
    [menuBar addItem:appItem];
    appItem.submenu = [[NSMenu alloc] initWithTitle:@"ワンセグ視聴"];
    [appItem.submenu addItemWithTitle:@"ワンセグ視聴を終了" action:@selector(terminate:) keyEquivalent:@"q"];
    NSMenuItem *channelItem = [NSMenuItem new];
    [menuBar addItem:channelItem];
    channelItem.submenu = [[NSMenu alloc] initWithTitle:@"チャンネル"];
    NSMenuItem *previous = [channelItem.submenu addItemWithTitle:@"前のチャンネル"
        action:@selector(previousStation:) keyEquivalent:[NSString stringWithFormat:@"%C", (unichar)NSLeftArrowFunctionKey]];
    NSMenuItem *next = [channelItem.submenu addItemWithTitle:@"次のチャンネル"
        action:@selector(nextStation:) keyEquivalent:[NSString stringWithFormat:@"%C", (unichar)NSRightArrowFunctionKey]];
    previous.target = next.target = self;
    NSApp.mainMenu = menuBar;
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 720, 488)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"ワンセグ視聴";
    self.window.minSize = NSMakeSize(500, 340);
    self.window.delegate = self;
    NSView *content = self.window.contentView;
    self.video = [NSView new];
    self.video.wantsLayer = YES;
    self.video.layer.backgroundColor = NSColor.blackColor.CGColor;
    self.video.layer.contentsGravity = kCAGravityResizeAspect;
    self.video.translatesAutoresizingMaskIntoConstraints = NO;
    [content addSubview:self.video];

    self.stations = [[NSPopUpButton alloc] initWithFrame:NSZeroRect pullsDown:NO];
    self.stations.target = self;
    self.stations.action = @selector(selectStation:);
    [self.stations.widthAnchor constraintGreaterThanOrEqualToConstant:190].active = YES;
    [self loadStations];
    self.scanButton = [NSButton buttonWithTitle:@"チャンネル検索" target:self action:@selector(scan:)];
    self.toggle = [NSButton buttonWithTitle:@"視聴開始" target:self action:@selector(togglePlayback:)];
    self.toggle.keyEquivalent = @"\r";
    NSStackView *controls = [NSStackView stackViewWithViews:@[
        self.stations, self.toggle, self.scanButton]];
    controls.spacing = 10;
    controls.translatesAutoresizingMaskIntoConstraints = NO;
    [content addSubview:controls];
    self.programme = [NSTextField labelWithString:@"チャンネルを選ぶと視聴を開始します。"];
    self.programme.font = [NSFont systemFontOfSize:17 weight:NSFontWeightSemibold];
    self.programme.lineBreakMode = NSLineBreakByTruncatingTail;
    self.programme.translatesAutoresizingMaskIntoConstraints = NO;
    [content addSubview:self.programme];
    self.status = [NSTextField labelWithString:self.engine ? @"DT-H33/U2 · ワンセグ" : @"VLCを初期化できませんでした。"];
    self.status.font = [NSFont systemFontOfSize:NSFont.smallSystemFontSize];
    self.status.textColor = NSColor.secondaryLabelColor;
    self.status.lineBreakMode = NSLineBreakByTruncatingTail;
    self.status.translatesAutoresizingMaskIntoConstraints = NO;
    [content addSubview:self.status];
    [NSLayoutConstraint activateConstraints:@[
        [controls.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
        [controls.topAnchor constraintEqualToAnchor:content.topAnchor constant:14],
        [self.programme.topAnchor constraintEqualToAnchor:controls.bottomAnchor constant:14],
        [self.programme.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
        [self.programme.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-16],
        [self.video.topAnchor constraintEqualToAnchor:self.programme.bottomAnchor constant:8],
        [self.video.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
        [self.video.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-16],
        [self.status.topAnchor constraintEqualToAnchor:self.video.bottomAnchor constant:10],
        [self.status.leadingAnchor constraintEqualToAnchor:self.video.leadingAnchor],
        [self.status.trailingAnchor constraintEqualToAnchor:self.video.trailingAnchor],
        [self.status.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-12]
    ]];
    self.toggle.enabled = self.engine != NULL;
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    if (self.smoke && self.engine) {
        [self.stations selectItemWithTag:52648];
        [self togglePlayback:nil];
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 22 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            if (!self.displayedVideo) [NSApp terminate:nil];
        });
    }
}

- (void)loadStations {
    NSInteger previous = self.stations.selectedItem.tag;
    if (!previous) previous = [NSUserDefaults.standardUserDefaults integerForKey:@"LastService"];
    id channels = ReadJSON(@"work/viewer-channels.json");
    self.channels = [channels isKindOfClass:NSArray.class] && [channels count] ? channels :
        @[];
    [self.stations removeAllItems];
    for (NSDictionary *station in self.channels) {
        NSString *name = [station[@"name"] length] ? station[@"name"] : @"局名未取得";
        [self.stations addItemWithTitle:[NSString stringWithFormat:@"%@ · %@ch", name, station[@"channel"]]];
        self.stations.lastItem.tag = [station[@"service"] integerValue];
        self.stations.lastItem.representedObject = station;
    }
    if (previous) [self.stations selectItemWithTag:previous];
}

- (void)moveStation:(NSInteger)offset {
    NSInteger count = self.stations.numberOfItems;
    if (count < 2 || self.scanTask || self.stopping) return;
    [self.stations selectItemAtIndex:(self.stations.indexOfSelectedItem + count + offset) % count];
    [self selectStation:nil];
}
- (void)previousStation:(id)sender { [self moveStation:-1]; }
- (void)nextStation:(id)sender { [self moveStation:1]; }

- (void)selectStation:(id)sender {
    if (!self.engine || self.scanTask || self.stopping) return;
    if (self.player) {
        self.pendingTune = YES;
        [self stop:@"チャンネルを切り替えています…"];
    } else {
        [self togglePlayback:nil];
    }
}

- (void)scan:(id)sender {
    if (self.scanTask) {
        if (self.scanTask.running) [self.scanTask terminate];
        self.status.stringValue = @"検索を中止しています…";
        return;
    }
    if (self.player || self.stopping) return;
    NSURL *progress = [NSURL fileURLWithPath:At(@"work/viewer-progress.json")];
    [NSFileManager.defaultManager removeItemAtURL:progress error:NULL];
    self.scanTask = Guide(@[@"scan", At(@"work/viewer-channels.json"), progress.path, TunerSerial()]);
    self.scanTask.standardOutput = self.scanTask.standardError = NSFileHandle.fileHandleWithNullDevice;
    NSError *error = nil;
    if (![self.scanTask launchAndReturnError:&error]) {
        self.scanTask = nil;
        self.status.stringValue = error.localizedDescription;
        return;
    }
    self.stations.enabled = self.toggle.enabled = NO;
    self.scanButton.title = @"検索を中止";
    self.status.stringValue = @"受信できるチャンネルを検索中…";
    self.scanTimer = [NSTimer scheduledTimerWithTimeInterval:0.5 target:self selector:@selector(checkScan:)
                                                  userInfo:nil repeats:YES];
}

- (void)checkScan:(NSTimer *)timer {
    NSDictionary *progress = ReadJSON(@"work/viewer-progress.json");
    if (self.scanTask.running) {
        if ([progress[@"message"] length]) self.status.stringValue = progress[@"message"];
        return;
    }
    [timer invalidate];
    self.scanTimer = nil;
    self.scanTask = nil;
    [self loadStations];
    self.scanButton.title = @"チャンネル検索";
    self.stations.enabled = YES;
    self.toggle.enabled = self.engine != NULL;
    self.status.stringValue = [progress[@"done"] boolValue] ? progress[@"message"] : @"検索を中止しました。";
    if (self.quitting) [NSApp replyToApplicationShouldTerminate:YES];
}

- (void)togglePlayback:(id)sender {
    if (self.player) { [self stop:@"停止しました。"]; return; }
    if (self.scanTask || self.stopping) return;
    self.activeStation = self.stations.selectedItem.representedObject;
    NSInteger channel = [self.activeStation[@"channel"] integerValue];
    NSInteger service = [self.activeStation[@"service"] integerValue];
    if (!self.activeStation) return;
    if (!self.smoke) [NSUserDefaults.standardUserDefaults setInteger:service forKey:@"LastService"];
    NSString *logPath = At(@"work/viewer.log");
    [NSFileManager.defaultManager createFileAtPath:logPath contents:nil attributes:@{NSFilePosixPermissions: @0600}];
    self.log = [NSFileHandle fileHandleForWritingAtPath:logPath];
    [self.log truncateFileAtOffset:0];
    self.pipe = [NSPipe pipe];
    NSPipe *incoming = [NSPipe pipe];
    NSString *metadata = At(@"work/viewer-now.json");
    [NSFileManager.defaultManager removeItemAtPath:metadata error:NULL];
    self.relay = Guide(@[@"relay", metadata]);
    self.relay.standardInput = incoming;
    self.relay.standardOutput = self.pipe;
    self.relay.standardError = self.log ?: NSFileHandle.fileHandleWithStandardError;
    self.task = Tune(channel, incoming, self.log ?: NSFileHandle.fileHandleWithStandardError);
    self.frameSink = [FrameSink new];
    self.frameSink.view = self.video;
    atomic_init(&self.frameSink->active, true);
    atomic_init(&self.frameSink->frames, 0);
    self.player = NewPlayer(self.engine, self.pipe.fileHandleForReading.fileDescriptor, service, self.frameSink);
    NSError *error = nil;
    if (!self.player || ![self.relay launchAndReturnError:&error] || ![self.task launchAndReturnError:&error]) {
        [self stop:error.localizedDescription ?: @"再生を準備できませんでした。"];
        return;
    }
    [self.pipe.fileHandleForWriting closeFile];
    if (libvlc_media_player_play(self.player) != 0) { [self stop:@"再生を開始できませんでした。"]; return; }
    self.scanButton.enabled = NO;
    self.displayedVideo = NO;
    self.toggle.title = @"停止";
    self.status.stringValue = @"受信を開始しています…";
    self.programme.stringValue = @"放送中の番組情報を取得しています…";
    self.timer = [NSTimer scheduledTimerWithTimeInterval:0.25 target:self selector:@selector(check:)
                                              userInfo:NSDate.date repeats:YES];
}

- (void)check:(NSTimer *)timer {
    BOOL hasImage = self.frameSink && atomic_load(&self.frameSink->frames) > 0;
    if (!self.task.running || !self.relay.running) {
        NSString *logText = [NSString stringWithContentsOfFile:At(@"work/viewer.log") encoding:NSUTF8StringEncoding error:NULL];
        NSString *detail = [[logText stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]
                             componentsSeparatedByString:@"\n"].lastObject;
        [self stop:detail.length ? detail : @"受信が終了しました。USBとアンテナを確認してください。"];
    } else if (hasImage) {
        self.status.stringValue = [NSString stringWithFormat:@"視聴中 · 物理%@ch · ワンセグ", self.activeStation[@"channel"]];
    } else if ([(NSDate *)timer.userInfo timeIntervalSinceNow] < -15) {
        self.status.stringValue = @"映像待ち · アンテナや受信状態を確認してください。";
    }
    NSArray *guide = ReadJSON(@"work/viewer-now.json");
    for (NSDictionary *entry in guide) {
        if (![entry[@"service"] isEqual:self.activeStation[@"service"]]) continue;
        NSString *title = entry[@"title"];
        self.programme.stringValue = title.length ? title : @"現在の番組名は取得できていません。";
        if (self.smoke && hasImage && title.length && !self.displayedVideo) {
            self.displayedVideo = YES;
            NSString *result = [NSString stringWithFormat:@"%@\n%@\n", self.status.stringValue, title];
            [result writeToFile:At(@"work/viewer-smoke.txt") atomically:YES encoding:NSUTF8StringEncoding error:NULL];
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
                [NSApp terminate:nil];
            });
        }
        break;
    }
}

- (void)stop:(NSString *)message {
    if (self.stopping) return;
    if (self.smoke && !self.displayedVideo)
        [message writeToFile:At(@"work/viewer-smoke.txt") atomically:YES encoding:NSUTF8StringEncoding error:NULL];
    [self.timer invalidate];
    self.timer = nil;
    self.stopping = YES;
    self.toggle.enabled = NO;
    self.status.stringValue = message;
    NSTask *task = self.task;
    NSTask *relay = self.relay;
    FrameSink *sink = self.frameSink;
    if (sink) atomic_store(&sink->active, false);
    self.video.layer.contents = nil;
    NSPipe *pipe = self.pipe;
    NSFileHandle *log = self.log;
    libvlc_media_player_t *player = self.player;
    self.task = nil;
    self.relay = nil;
    self.frameSink = nil;
    self.pipe = nil;
    self.log = nil;
    self.player = NULL;
    if (task.running) [task terminate];
    if (relay.running) [relay terminate];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        if (player) {
            libvlc_media_player_stop(player);
            libvlc_media_player_release(player);
        }
        (void)sink;  // Hold the video callback context until VLC has stopped.
        [pipe.fileHandleForReading closeFile];
        [log closeFile];
        if (task.running) [task waitUntilExit];
        dispatch_async(dispatch_get_main_queue(), ^{
            self.stopping = NO;
            self.toggle.title = @"視聴開始";
            self.toggle.enabled = self.engine != NULL;
            self.scanButton.enabled = YES;
            if (self.quitting) [NSApp replyToApplicationShouldTerminate:YES];
            else if (self.pendingTune) {
                self.pendingTune = NO;
                [self togglePlayback:nil];
            }
        });
    });
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)app { return YES; }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)app {
    if (self.scanTask) {
        self.quitting = YES;
        if (self.scanTask.running) [self.scanTask terminate];
        return NSTerminateLater;
    }
    if (!self.player && !self.stopping) return NSTerminateNow;
    self.quitting = YES;
    if (!self.stopping) [self stop:@"終了しています…"];
    return NSTerminateLater;
}
- (void)applicationWillTerminate:(NSNotification *)note {
    if (self.engine) libvlc_release(self.engine);
}
@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        __attribute__((objc_precise_lifetime)) Viewer *viewer = [Viewer new];
        viewer.smoke = argc == 2 && strcmp(argv[1], "--smoke-live") == 0;
        app.delegate = viewer;
        [app run];
    }
    return 0;
}
