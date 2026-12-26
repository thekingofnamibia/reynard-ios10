//
//  main.m
//  Reynard
//
//  Created by Minh Ton on 20/2/26.
//

// https://github.com/LiveContainer/LiveContainer/blob/382fca93abfa01e08b7df6601e6238840aaf3a4a/LiveProcess/main.m

#import <Foundation/Foundation.h>
#import <dlfcn.h>
#import <objc/runtime.h>
#import <os/log.h>

static void hook_do_nothing(void) {}

__attribute__((used, visibility("default"))) int NSExtensionMain(int argc,
                                                                 char *argv[]) {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wundeclared-selector"
  Class decoderClass = NSClassFromString(@"NSXPCDecoder");
  SEL validateSelector = @selector
      (_validateAllowedClass:
                      forKey:allowingInvocations:);
  if (decoderClass && validateSelector) {
    Method validateMethod =
        class_getInstanceMethod(decoderClass, validateSelector);
    if (validateMethod) {
      method_setImplementation(validateMethod, (IMP)hook_do_nothing);
    }
  }
#pragma clang diagnostic pop

  int (*origNSExtensionMain)(int, char **) =
      (int (*)(int, char **))dlsym(RTLD_NEXT, "NSExtensionMain");
  if (!origNSExtensionMain) {
    os_log_error(OS_LOG_DEFAULT, "NSExtensionMain symbol not found");
    return 1;
  }
  return origNSExtensionMain(argc, argv);
}
