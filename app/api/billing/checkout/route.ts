import { z } from "zod";
import { jsonError } from "@/lib/utils";
import { getAuthenticatedUser } from "@/lib/auth-guard";
import { BILLING_PACKAGES } from "@/lib/billing/packages";
import { checkOriginGuard, checkRateLimitGuard } from "@/lib/security/route-guard";
const Body=z.object({packageId:z.string()});
export async function POST(request:Request){
 const originError = checkOriginGuard(request);
 if (originError) return originError;
 if (process.env.PAYMENTS_ENABLED !== "true" || process.env.PAYMENTS_FULFILLMENT_READY !== "true") return jsonError("PAYMENTS_DISABLED", "Payments remain disabled until pricing and transactional credit fulfillment are approved and tested.", 503);
 const user = await getAuthenticatedUser();
 if (!user) return jsonError("UNAUTHENTICATED", "Sign in before purchasing credits.", 401);
 const rlError = await checkRateLimitGuard(`checkout:${user.id}`, 10, 60_000);
 if (rlError) return rlError;
 const parsed=Body.safeParse(await request.json().catch(()=>null)); if(!parsed.success)return jsonError("VALIDATION_ERROR","Invalid package.",422);
 const item=BILLING_PACKAGES[parsed.data.packageId]; if(!item)return jsonError("PACKAGE_NOT_FOUND","Package is unavailable.",404);
 const id=process.env.RAZORPAY_KEY_ID, secret=process.env.RAZORPAY_KEY_SECRET;
 if(!id||!secret)return jsonError("PAYMENTS_NOT_CONFIGURED","Payment checkout is not enabled. Configure Razorpay credentials and finalize pricing before accepting payments.",503);
 const auth=Buffer.from(`${id}:${secret}`).toString("base64");
 const result=await fetch("https://api.razorpay.com/v1/orders",{method:"POST",headers:{Authorization:`Basic ${auth}`,"Content-Type":"application/json"},body:JSON.stringify({amount:item.amount,currency:item.currency,receipt:`iv_${Date.now()}`,notes:{packageId:parsed.data.packageId,credits:String(item.credits),userId:user.id}})});
 const data=await result.json(); if(!result.ok)return jsonError("PAYMENT_ORDER_FAILED","Payment order could not be created.",502);
 return Response.json({data:{orderId:data.id,amount:data.amount,currency:data.currency,keyId:id,package:item.name,credits:item.credits}});
}
