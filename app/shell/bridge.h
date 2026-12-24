#pragma once
// What the menus, written in Swift, and the game shell know about each other. Objective-C only.
#import <AppKit/AppKit.h>

NS_ASSUME_NONNULL_BEGIN

typedef NS_ENUM(NSInteger, SFPace) { SFPaceEqual, SFPaceAhead, SFPaceBehind };
typedef NS_ENUM(NSInteger, SFSettingPage) { SFSettingPageControls, SFSettingPageVideo, SFSettingPageAudio, SFSettingPageHud, SFSettingPageGame };
typedef NS_ENUM(NSInteger, SFSettingKind) { SFSettingKindToggle, SFSettingKindNumber, SFSettingKindPercent, SFSettingKindChoice };
typedef NS_ENUM(NSInteger, SFSound) { SFSoundMove, SFSoundSelect, SFSoundBack, SFSoundAdjust };

// The screen that a situation starts with. Map list and settings open on top of these.
typedef NS_ENUM(NSInteger, SFRoot) { SFRootNone, SFRootTitle, SFRootLoading, SFRootPause, SFRootReplayPause, SFRootFinish };

@interface SFMap : NSObject
@property(nonatomic, copy) NSString* name;
@property(nonatomic, copy) NSString* title;
@property(nonatomic, copy) NSString* detail;
@property(nonatomic, copy) NSString* movement;  // the preset that would be used now
@property(nonatomic, copy) NSString* stages;  // "9 stages"
@property(nonatomic) BOOL community;  // made by players for other games
@property(nonatomic, copy) NSString* credits;  // empty for our own
@property(nonatomic) NSInteger tier;  // difficulty from 1, 0 if unknown
@property(nonatomic, nullable) NSImage* thumbnail;
@property(nonatomic, copy, nullable) NSString* best;
@property(nonatomic, copy, nullable) NSString* bestDate;
@property(nonatomic) NSInteger finishes;
@property(nonatomic) BOOL hasReplay;
@property(nonatomic) BOOL hasRoute;  // a recorded clean run to learn from
@property(nonatomic) BOOL training;
@end

@interface SFResult : NSObject
@property(nonatomic, copy) NSString* mapTitle;
@property(nonatomic, copy) NSString* movement;
@property(nonatomic, copy) NSString* time;
@property(nonatomic, copy, nullable) NSString* difference;  // to the best run before this one
@property(nonatomic) SFPace pace;
@property(nonatomic) BOOL isBest;
@property(nonatomic, copy, nullable) NSString* best;  // the best time now
@property(nonatomic, copy, nullable) NSString* nextMapTitle;
@end

@interface SFSetting : NSObject
@property(nonatomic) NSInteger identifier;
@property(nonatomic) SFSettingPage page;
@property(nonatomic) SFSettingKind kind;
@property(nonatomic, copy) NSString* key;
@property(nonatomic, copy) NSString* label;
@property(nonatomic, copy) NSString* help;
@property(nonatomic) float minimum, maximum, step, initial;
@property(nonatomic, copy) NSArray<NSString*>* choices;
@end

@interface SFBinding : NSObject
@property(nonatomic) NSInteger action;
@property(nonatomic, copy) NSString* label;
@property(nonatomic, copy) NSArray<NSString*>* keyNames;
@property(nonatomic, copy) NSArray<NSNumber*>* keyCodes;
@end

// Everything the menus can ask for.
@protocol SFActions <NSObject>
@property(nonatomic, readonly) NSString* appName;
@property(nonatomic, readonly) NSArray<SFMap*>* maps;
@property(nonatomic, readonly) NSArray<SFSetting*>* settings;
@property(nonatomic, readonly) NSArray<SFBinding*>* bindings;
@property(nonatomic, readonly) NSInteger maximumKeys;

- (void)playMap:(NSString*)name;
- (void)watchBestOnMap:(NSString*)name;
- (void)watchRouteOnMap:(NSString*)name;
- (void)watchLastRun;
- (void)playNextMap;
- (void)resume;
- (void)restart;
- (void)leaveToTitle;
- (void)quit;

- (float)valueOf:(NSInteger)setting;
- (void)setValue:(float)value of:(NSInteger)setting;  // choices of the picture wait for applyPicture
- (void)resetSettingsOnPage:(SFSettingPage)page;
- (nullable NSString*)noteForSetting:(NSInteger)setting;  // extra line that depends on the value

// The size, shape, rate and place of the picture are tried before they are kept.
@property(nonatomic, readonly) BOOL pictureChanged;  // something was chosen that is not used yet
@property(nonatomic, readonly) NSString* pictureText;  // what is used now
- (void)applyPicture;
- (void)keepPicture:(BOOL)keep;  // or goes back to the last ones that were kept

// Returns the label of the action that lost the key, if any.
- (nullable NSString*)bindKey:(NSInteger)code replacing:(NSInteger)oldCode toAction:(NSInteger)action;  // oldCode -1 adds
- (void)unbindKey:(NSInteger)code fromAction:(NSInteger)action;

- (void)playSound:(SFSound)sound;
@end

NS_ASSUME_NONNULL_END
