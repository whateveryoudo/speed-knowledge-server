import { TypeOrmModule } from "@nestjs/typeorm";
import { Notification } from "./entities/notification.entity";
import { NotificationService } from "./notification.service";
import { NotificationController } from "./notification.controller";
import { Module } from "@nestjs/common";
import { HttpModule } from "@nestjs/axios";
import { NotificationGateway } from "./notification.getway";
@Module({
    imports: [TypeOrmModule.forFeature([Notification]), HttpModule],
    controllers: [NotificationController],
    providers: [NotificationService, NotificationGateway],
    exports: [NotificationService],
})  
export class NotificationModule {}