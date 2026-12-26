//
//  UICompat.swift
//  Reynard
//
//  iOS 10 and iOS 12 compatibility shims for UIKit APIs introduced in iOS 11+.
//  Each accessor returns the native semantic value on the version that has it,
//  and a fixed fallback on older systems (no dark mode, and no safe-area
//  insets on iOS 10 devices).
//

import UIKit

extension UIColor {
    static var appLabel: UIColor {
        if #available(iOS 13.0, *) { return .label }
        return .black
    }
    static var appSecondaryLabel: UIColor {
        if #available(iOS 13.0, *) { return .secondaryLabel }
        return UIColor(white: 0.24, alpha: 0.6)
    }
    static var appTertiaryLabel: UIColor {
        if #available(iOS 13.0, *) { return .tertiaryLabel }
        return UIColor(white: 0.24, alpha: 0.3)
    }
    static var appSystemBackground: UIColor {
        if #available(iOS 13.0, *) { return .systemBackground }
        return .white
    }
    static var appSecondarySystemBackground: UIColor {
        if #available(iOS 13.0, *) { return .secondarySystemBackground }
        return UIColor(white: 0.95, alpha: 1)
    }
    static var appTertiarySystemBackground: UIColor {
        if #available(iOS 13.0, *) { return .tertiarySystemBackground }
        return .white
    }
    static var appSystemGroupedBackground: UIColor {
        if #available(iOS 13.0, *) { return .systemGroupedBackground }
        return UIColor(red: 0.95, green: 0.95, blue: 0.97, alpha: 1)
    }
    static var appSecondarySystemGroupedBackground: UIColor {
        if #available(iOS 13.0, *) { return .secondarySystemGroupedBackground }
        return .white
    }
    static var appSystemFill: UIColor {
        if #available(iOS 13.0, *) { return .systemFill }
        return UIColor(white: 0.47, alpha: 0.2)
    }
    static var appSecondarySystemFill: UIColor {
        if #available(iOS 13.0, *) { return .secondarySystemFill }
        return UIColor(white: 0.47, alpha: 0.16)
    }
    static var appTertiarySystemFill: UIColor {
        if #available(iOS 13.0, *) { return .tertiarySystemFill }
        return UIColor(white: 0.46, alpha: 0.12)
    }
    static var appQuaternarySystemFill: UIColor {
        if #available(iOS 13.0, *) { return .quaternarySystemFill }
        return UIColor(white: 0.45, alpha: 0.08)
    }
    static var appSeparator: UIColor {
        if #available(iOS 13.0, *) { return .separator }
        return UIColor(white: 0.24, alpha: 0.29)
    }
    static var appLink: UIColor {
        if #available(iOS 13.0, *) { return .link }
        return UIColor(red: 0, green: 0.478, blue: 1, alpha: 1)
    }
    static var appPlaceholderText: UIColor {
        if #available(iOS 13.0, *) { return .placeholderText }
        return UIColor(white: 0.24, alpha: 0.3)
    }
    static var appSystemGray4: UIColor {
        if #available(iOS 13.0, *) { return .systemGray4 }
        return UIColor(red: 0.82, green: 0.82, blue: 0.84, alpha: 1)
    }
    static var appSystemGray5: UIColor {
        if #available(iOS 13.0, *) { return .systemGray5 }
        return UIColor(red: 0.90, green: 0.90, blue: 0.92, alpha: 1)
    }
    static var appSystemGray6: UIColor {
        if #available(iOS 13.0, *) { return .systemGray6 }
        return UIColor(red: 0.95, green: 0.95, blue: 0.97, alpha: 1)
    }
    /// Backport of dynamic light/dark colors (iOS 13+). On iOS 10/12 this
    /// returns the light color directly and never evaluates a dark-mode closure.
    static func appDynamic(light: UIColor, dark: UIColor) -> UIColor {
        if #available(iOS 13.0, *) {
            return UIColor { traits in
                let color = traits.userInterfaceStyle == .dark ? dark : light
                return color.appResolved(with: traits)
            }
        }
        return light
    }
    /// Backport of `resolvedColor(with:)` (iOS 13+). Colors are static on iOS 12.
    func appResolved(with traits: UITraitCollection) -> UIColor {
        if #available(iOS 13.0, *) { return resolvedColor(with: traits) }
        return self
    }
}

// MARK: - Trait appearance compatibility

extension UITraitCollection {
    /// Dark mode is available on iOS 13+; iOS 10/12 always use light appearance.
    var appIsDark: Bool {
        if #available(iOS 13.0, *) {
            return userInterfaceStyle == .dark
        }
        return false
    }

    /// True when the appearance style changed on iOS 13+; always false on iOS 10/12.
    func appHasDifferentUserInterfaceStyle(from previous: UITraitCollection?) -> Bool {
        guard #available(iOS 13.0, *) else { return false }
        return previous?.userInterfaceStyle != userInterfaceStyle
    }
}

extension UIStatusBarStyle {
    /// `.darkContent` on iOS 13+; `.default` (dark text) on iOS 12.
    static var compatDarkContent: UIStatusBarStyle {
        if #available(iOS 13.0, *) { return .darkContent }
        return .default
    }
}

extension UIFont {
    /// Backport of `monospacedSystemFont(ofSize:weight:)` (iOS 13+).
    /// Menlo ships on all iOS versions; falls back to the system font.
    static func appMonospacedSystemFont(ofSize size: CGFloat, weight: UIFont.Weight) -> UIFont {
        if #available(iOS 13.0, *) { return .monospacedSystemFont(ofSize: size, weight: weight) }
        return UIFont(name: "Menlo-Regular", size: size) ?? .systemFont(ofSize: size, weight: weight)
    }
}

extension UITableView.Style {    /// `.insetGrouped` on iOS 13+, falling back to `.grouped` on iOS 12.
    static var appGrouped: UITableView.Style {
        if #available(iOS 13.0, *) { return .insetGrouped }
        return .grouped
    }
}

extension CALayer {
    /// Applies the continuous (squircle) corner curve on iOS 13+; no-op on iOS 12.
    func applyContinuousCornerCurve() {
        if #available(iOS 13.0, *) {
            cornerCurve = .continuous
        }
    }
}

extension UISearchBar {
    /// The inner search text field on iOS 13+, or the search bar itself on iOS 12
    /// (used only for layout alignment). 见 AGENTS.md“iOS 12 兼容门禁清单”.
    var compatAlignmentView: UIView {
        if #available(iOS 13.0, *) { return searchTextField }
        return self
    }
}

extension UIBlurEffect.Style {
    /// `.systemChromeMaterial` on iOS 13+, `.regular` on iOS 12.
    static var appChromeMaterial: UIBlurEffect.Style {
        if #available(iOS 13.0, *) { return .systemChromeMaterial }
        return .regular
    }
    /// `.systemMaterial` on iOS 13+, `.regular` on iOS 12.
    static var appMaterial: UIBlurEffect.Style {
        if #available(iOS 13.0, *) { return .systemMaterial }
        return .regular
    }
}

/// iOS 12 fallback for the missing context-menu API: an action sheet anchored
/// to the source view. iOS 13+ keeps the real `UIMenu` paths; call this only
/// from `else` branches of `#available(iOS 13.0, *)` gates.
struct CompatMenuAction {
    let title: String
    let style: UIAlertAction.Style
    let handler: () -> Void

    init(title: String, style: UIAlertAction.Style = .default, handler: @escaping () -> Void) {
        self.title = title
        self.style = style
        self.handler = handler
    }
}

extension UIView {
    func compatPresentMenu(_ actions: [CompatMenuAction]) {
        guard !actions.isEmpty else { return }
        var responder: UIResponder? = self
        while responder != nil, !(responder is UIViewController) {
            responder = responder?.next
        }
        guard let viewController = responder as? UIViewController else { return }
        let sheet = UIAlertController(title: nil, message: nil, preferredStyle: .actionSheet)
        for action in actions {
            sheet.addAction(UIAlertAction(title: action.title, style: action.style) { _ in
                action.handler()
            })
        }
        sheet.addAction(UIAlertAction(title: NSLocalizedString("Cancel", comment: ""), style: .cancel))
        if let popover = sheet.popoverPresentationController {
            popover.sourceView = self
            popover.sourceRect = bounds
        }
        viewController.present(sheet, animated: true)
    }
}

extension UIVisualEffectView {    /// iOS 12 backdrop-blur kill-switch. Backdrop blur resamples everything
    /// underneath every frame (scrolling/video), which the A7 cannot afford;
    /// on iOS 12 this clears the effect so the caller can use an opaque
    /// contentView color instead. No-op on iOS 13+.
    /// Pair with `view.effect == nil ? <opaque> : <translucent>` colors.
    func appDisableBackdropBlurForIOS12() {
        if #unavailable(iOS 13.0) {
            effect = nil
        }
    }
}

extension UIWindow {
    /// Scene activation state on iOS 13+; always true on iOS 12 (no scenes).
    var compatIsForegroundActive: Bool {
        if #available(iOS 13.0, *) { return windowScene?.activationState == .foregroundActive }
        return true
    }
}

extension UIView {
    /// Scene interface orientation on iOS 13+; nil on iOS 12 (no scenes).
    var compatInterfaceOrientation: UIInterfaceOrientation? {
        if #available(iOS 13.0, *) { return window?.windowScene?.interfaceOrientation }
        return nil
    }
}

// MARK: - iOS 10 compatibility shims for iOS 11+ UIKit APIs

/// iOS 10 fallback for `UIFontMetrics` (iOS 11+).
/// On iOS 10, scale from the body Dynamic Type setting and keep the font descriptor traits.
struct AppFontMetrics {
    private static let referenceBodyPointSize: CGFloat = 17
    private static let minimumPointSize: CGFloat = 1
    private static let maximumPointSize: CGFloat = 256

    private let textStyle: UIFont.TextStyle

    init(forTextStyle textStyle: UIFont.TextStyle) {
        self.textStyle = textStyle
    }

    func scaledFont(for font: UIFont) -> UIFont {
        if #available(iOS 11.0, *) {
            return UIFontMetrics(forTextStyle: textStyle).scaledFont(for: font)
        }
        return AppFontMetrics.iOS10ScaledFont(font)
    }

    func scaledValue(for value: CGFloat) -> CGFloat {
        if #available(iOS 11.0, *) {
            return UIFontMetrics(forTextStyle: textStyle).scaledValue(for: value)
        }
        return value * AppFontMetrics.iOS10Scale
    }

    private static var iOS10Scale: CGFloat {
        let bodyPointSize = UIFont.preferredFont(forTextStyle: .body).pointSize
        guard bodyPointSize.isFinite, bodyPointSize > 0 else {
            return 1
        }
        return min(max(bodyPointSize / referenceBodyPointSize, 0.5), 3)
    }

    private static func iOS10ScaledFont(_ font: UIFont) -> UIFont {
        let scaledPointSize = font.pointSize * iOS10Scale
        guard scaledPointSize.isFinite else {
            return font
        }
        let pointSize = min(max(scaledPointSize.rounded(), minimumPointSize), maximumPointSize)
        return UIFont(descriptor: font.fontDescriptor, size: pointSize)
    }
}

extension UITableView {
    /// Uses `performBatchUpdates` on iOS 11+ and the legacy begin/end pair on iOS 10.
    func appPerformBatchUpdates(_ updates: (() -> Void)?, completion: ((Bool) -> Void)? = nil) {
        if #available(iOS 11.0, *) {
            performBatchUpdates(updates, completion: completion)
            return
        }
        beginUpdates()
        updates?()
        endUpdates()
        completion?(true)
    }
}

extension UIScrollView {
    /// `adjustedContentInset` is iOS 11+; iOS 10 only has `contentInset`.
    var appAdjustedContentInset: UIEdgeInsets {
        if #available(iOS 11.0, *) {
            return adjustedContentInset
        }
        return contentInset
    }

    /// Disables automatic inset adjustment. On iOS 10 this is controlled by the owning view controller.
    func appDisableAutomaticContentInsetAdjustment() {
        if #available(iOS 11.0, *) {
            contentInsetAdjustmentBehavior = .never
            return
        }
        var responder: UIResponder? = next
        while let current = responder {
            if let viewController = current as? UIViewController {
                viewController.automaticallyAdjustsScrollViewInsets = false
                return
            }
            responder = current.next
        }
    }
}

extension UIStackView {
    /// `setCustomSpacing(_:after:)` is iOS 11+. iOS 10 keeps the stack's normal spacing.
    func appSetCustomSpacing(_ spacing: CGFloat, after arrangedSubview: UIView) {
        if #available(iOS 11.0, *) {
            setCustomSpacing(spacing, after: arrangedSubview)
        }
    }
}

extension UINavigationItem {
    /// Large titles are iOS 11+; the property is a no-op on iOS 10.
    func appDisableLargeTitle() {
        if #available(iOS 11.0, *) {
            largeTitleDisplayMode = .never
        }
    }
}

extension UIView {
    /// Rounds the two top corners on iOS 11+. iOS 10 has no `maskedCorners`, so all corners use the radius.
    func appApplyTopCornerRadius(_ radius: CGFloat) {
        layer.cornerRadius = radius
        if #available(iOS 11.0, *) {
            layer.maskedCorners = [.layerMinXMinYCorner, .layerMaxXMinYCorner]
        }
    }

    /// Horizontal safe-area anchors. iOS 10 devices have no notch, so the view edges are the safe area.
    var appSafeLeadingAnchor: NSLayoutXAxisAnchor {
        if #available(iOS 11.0, *) { return safeAreaLayoutGuide.leadingAnchor }
        return leadingAnchor
    }

    var appSafeTrailingAnchor: NSLayoutXAxisAnchor {
        if #available(iOS 11.0, *) { return safeAreaLayoutGuide.trailingAnchor }
        return trailingAnchor
    }

    var appSafeCenterXAnchor: NSLayoutXAxisAnchor {
        if #available(iOS 11.0, *) { return safeAreaLayoutGuide.centerXAnchor }
        return centerXAnchor
    }

    /// Vertical safe-area anchors for plain views. iOS 10 views have no per-view safe-area inset.
    var appSafeTopAnchor: NSLayoutYAxisAnchor {
        if #available(iOS 11.0, *) { return safeAreaLayoutGuide.topAnchor }
        return topAnchor
    }

    var appSafeBottomAnchor: NSLayoutYAxisAnchor {
        if #available(iOS 11.0, *) { return safeAreaLayoutGuide.bottomAnchor }
        return bottomAnchor
    }

    /// `safeAreaInsets` is iOS 11+; plain views on iOS 10 have no safe-area inset.
    var appSafeAreaInsets: UIEdgeInsets {
        if #available(iOS 11.0, *) { return safeAreaInsets }
        return .zero
    }
}

extension UIViewController {
    /// Top safe-area anchor for a controller's root view.
    /// iOS 10 uses the top layout guide, which covers the status bar and navigation bars.
    var appSafeAreaTopAnchor: NSLayoutYAxisAnchor {
        if #available(iOS 11.0, *) { return view.safeAreaLayoutGuide.topAnchor }
        return topLayoutGuide.bottomAnchor
    }

    /// Bottom safe-area anchor for a controller's root view.
    /// iOS 10 uses the bottom layout guide, which covers tab and tool bars.
    var appSafeAreaBottomAnchor: NSLayoutYAxisAnchor {
        if #available(iOS 11.0, *) { return view.safeAreaLayoutGuide.bottomAnchor }
        return bottomLayoutGuide.topAnchor
    }
}
