import Foundation
import Vision
import CoreImage
import AppKit
let args=CommandLine.arguments
let ctx=CIContext(options:[.useSoftwareRenderer:true])
let u=URL(fileURLWithPath:args[1])
let h=VNImageRequestHandler(url:u,options:[:])
let seg=VNGeneratePersonSegmentationRequest()
seg.qualityLevel = .accurate
seg.outputPixelFormat=kCVPixelFormatType_OneComponent8
let detect=VNDetectFaceLandmarksRequest()
do {
 try h.perform([seg,detect])
 guard let result=seg.results?.first,let face=detect.results?.max(by:{$0.boundingBox.width<$1.boundingBox.width}) else {throw NSError(domain:"未检测到人物，请重新选帧",code:2)}
 let mask=CIImage(cvPixelBuffer:result.pixelBuffer)
 try ctx.writePNGRepresentation(of:mask,to:URL(fileURLWithPath:args[2]),format:.L8,colorSpace:CGColorSpaceCreateDeviceGray())
 let rect=face.boundingBox
 print([rect.origin.x,1-rect.maxY,rect.width,rect.height])
} catch {FileHandle.standardError.write(Data("\(error)\n".utf8));exit(1)}
