// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "OpenDexInput",
    platforms: [.iOS(.v13), .macOS(.v11)],
    products: [.library(name: "OpenDexInput", targets: ["OpenDexInput"])],
    targets: [.target(name: "OpenDexInput")]
)
